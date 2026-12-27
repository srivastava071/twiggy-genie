import asyncio, contextlib, re
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from commerce import (
    Profile,
    BaseModel,
    Field,
    mcp,
    root,
    auth,
    transaction,
    identify,
    user,
    create,
    hashlib,
    hmac,
    secrets,
    sqlite3,
    session,
    os,
    json,
    order,
    view_cart,
)
from agent import respond
from sarvam import router
from groups import router as group_router
from commerce import preferences, hosting

transport = mcp.streamable_http_app()


@contextlib.asynccontextmanager
async def lifespan(app):
    seed_demo_accounts()
    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)
app.include_router(router)
app.include_router(group_router)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[
        "localhost",
        "127.0.0.1",
        "testserver",
        os.getenv("PUBLIC_HOST", "localhost"),
        os.getenv("RENDER_EXTERNAL_HOSTNAME", "localhost"),
        os.getenv("RAILWAY_PUBLIC_DOMAIN", "localhost"),
    ],
)


class Access:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        req = Request(scope)
        origins = {str(req.base_url).rstrip("/")}
        if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
            origins.add("https://" + os.environ["RENDER_EXTERNAL_HOSTNAME"])
        for host in ("RAILWAY_PUBLIC_DOMAIN", "PUBLIC_HOST"):
            if os.getenv(host):
                origins.add("https://" + os.environ[host])
        if req.headers.get("origin") and req.headers["origin"] not in origins:
            return await JSONResponse({"error": "Origin rejected"}, 403)(
                scope, receive, send
            )
        token = req.headers.get("authorization", "")
        key = auth.set(token[7:] if token.startswith("Bearer ") else "")
        try:
            if scope["path"] not in (
                "/",
                "/api/eval/token",
                "/api/login",
                "/api/signup",
                "/favicon.ico",
                "/group.js",
                "/healthz",
            ):
                with transaction() as c:
                    ok = identify(c)
                if not ok:
                    return await JSONResponse(
                        {"error": "Sign in first"},
                        401,
                        headers={"WWW-Authenticate": "Bearer"},
                    )(scope, receive, send)
            await self.app(scope, receive, send)
        finally:
            auth.reset(key)


app.add_middleware(Access)


@app.get("/group.js")
def group_ui():
    return FileResponse(root / "group.js", media_type="text/javascript")


@app.get("/healthz")
def health():
    with transaction() as c:
        c.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/")
def home():
    return FileResponse(root / "index.html")


class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=180)
    password: str = Field(min_length=8, max_length=128)


class Signup(Login):
    profile: Profile


def hashed(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=16384, r=8, p=2
    ).hex()


@app.post("/api/signup")
def signup(body: Signup):
    salt = secrets.token_hex(16)
    try:
        return create(
            body.profile, body.email.lower(), salt + hashed(body.password, salt)
        )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email already registered")


# Public test logins, listed in the README. They hold no real data and are
# recreated on start because a redeploy can reset the database.
DEMO_PASSWORD = "twiggy-demo-2026"
DEMO_ACCOUNTS = {
    "veg@twiggy.test": dict(city="Bengaluru", diet="veg", allergens=["peanut"]),
    "jain@twiggy.test": dict(city="Mumbai", diet="jain", budget=800),
    "nonveg@twiggy.test": dict(city="Hyderabad", diet="nonveg", budget=5000),
}


def seed_demo_accounts():
    for email, profile in DEMO_ACCOUNTS.items():
        with transaction() as c:
            known = c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone()
        if not known:
            with contextlib.suppress(HTTPException):
                signup(
                    Signup(
                        email=email, password=DEMO_PASSWORD, profile=Profile(**profile)
                    )
                )


@app.post("/api/login")
def login(body: Login):
    with transaction() as c:
        row = c.execute(
            "SELECT id,password FROM users WHERE email=?", (body.email.lower(),)
        ).fetchone()
    if not row or not hmac.compare_digest(
        row[1][32:], hashed(body.password, row[1][:32])
    ):
        raise HTTPException(401, "Check your email and password")
    with transaction() as c:
        return session(c, row[0])


@app.post("/api/eval/token")
def evaluate(profile: Profile):
    return create(profile)


@app.post("/api/logout")
def logout():
    from commerce import digest

    with transaction() as c:
        c.execute("DELETE FROM sessions WHERE hash=?", (digest(auth.get()),))
    return {"ok": True}


@app.get("/api/profile")
def profile():
    with user() as u:
        return u["profile"]


@app.get("/api/preferences")
def memory():
    with user() as u:
        prefs = preferences(u)
        return {
            k: prefs[k]
            for k in ("times", "favourite", "cuisine", "label")
            if k in prefs
        }


@app.put("/api/profile")
def update(profile: Profile):
    with user() as u:
        if hosting(u):
            raise HTTPException(409, "Close the group first.")
        u["group_cart"] = False
        u.update(
            profile=profile.model_dump(), cart={}, preview=None, chat=None, filters={}
        )
        return u["profile"]


@app.post("/api/tools/{name}")
async def commerce(name: str, body: dict):
    try:
        return (await mcp.call_tool(name, body))[1]
    except Exception:
        raise HTTPException(422, "Invalid tool or arguments")


class Message(BaseModel):
    smart: bool = False
    text: str = Field(min_length=1, max_length=500)


@app.post("/api/chat")
async def chat(message: Message):
    async def stream():
        queue = asyncio.Queue()

        async def emit(tool, args):
            await queue.put(dict(tool=tool, args=args))
            await asyncio.sleep(0)

        async def run():
            try:
                result = await respond(message.text, emit, message.smart)
                await queue.put(dict(cart=view_cart().model_dump()))
                for word in re.findall(r"(?:\S+\s*){1,4}", result):
                    await queue.put(dict(delta=word))
                    if not os.getenv("FAST_EVAL"):
                        await asyncio.sleep(0.005)
            finally:
                await queue.put(None)

        task = asyncio.create_task(run())
        try:
            while (event := await queue.get()) is not None:
                yield json.dumps(event) + "\n"
            await task
        finally:
            task.cancel()

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


@app.get("/api/events")
async def events():
    async def stream():
        last = None
        for _ in range(150):
            with transaction() as c:
                if not identify(c):
                    break
            current = order("").model_dump()
            state = json.dumps(dict(order=current, cart=view_cart().model_dump()))
            if state != last:
                yield "data: " + state + "\n\n"
                last = state
            await asyncio.sleep(2)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


app.mount("/", transport)
