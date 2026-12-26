import hashlib, hmac, json, math, os, re, secrets, sqlite3, time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field, model_validator, field_validator
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

root = Path(__file__).parent


def dataset(name):
    return json.loads((root / "data" / f"{name}.json").read_text(encoding="utf8"))


R = {
    r["id"]: {k: v for k, v in r.items() if k != "description"}
    for r in dataset("restaurants")
}
D = {d["id"]: d for d in dataset("dishes")}
cities = dict(
    Bengaluru=(12.972, 77.595),
    Mumbai=(19.076, 72.878),
    Delhi=(28.614, 77.209),
    Chennai=(13.083, 80.271),
    Pune=(18.52, 73.857),
    Hyderabad=(17.385, 78.487),
)
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
IST = timezone(timedelta(hours=5, minutes=30))


def within_hours(r, now=None):
    """Compare listed hours with Indian time. Ranges such as 18:00-02:00 cross midnight."""
    start, end = r["open_hours"].split("-")
    t = (now or datetime.now(IST)).strftime("%H:%M")
    return start <= t < end if start < end else t >= start or t < end


def normalize(a):
    a = a.lower().strip().replace(" ", "_").rstrip("s")
    return {
        "milk": "dairy",
        "groundnut": "peanut",
        "treenut": "tree_nut",
        "soya": "soy",
    }.get(a, a)


class Profile(BaseModel):
    city: str
    diet: Diet
    allergens: list[str] = []
    budget: int = Field(500, gt=0)
    address: str = Field("City centre", min_length=1, max_length=250)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("city", mode="before")
    @classmethod
    def known_city(cls, v):
        name = str(v).strip().title()
        return {"Bangalore": "Bengaluru", "New Delhi": "Delhi"}.get(name, name)

    @field_validator("diet", mode="before")
    @classmethod
    def known_diet(cls, v):
        name = re.sub(r"[^a-z]", "", str(v).lower())
        return {"vegetarian": "veg", "nonvegetarian": "nonveg"}.get(name, name)

    @field_validator("allergens")
    @classmethod
    def known(cls, v):
        values = [normalize(a) for a in v]
        if "nut" in values:
            values = [a for a in values if a != "nut"] + ["peanut", "tree_nut"]
        if set(values) - {
            "tree_nut",
            "peanut",
            "soy",
            "dairy",
            "egg",
            "shellfish",
            "gluten",
        }:
            raise ValueError("Unsupported allergen. Use the catalogue labels.")
        return values

    @model_validator(mode="after")
    def check(self):
        if self.city not in cities or (self.lat is None) != (self.lng is None):
            raise ValueError("Check city and coordinates")
        return self


class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    prep_minutes: int
    eta_minutes: int


class Restaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    open_now: bool
    price_band: int
    eta_minutes: int
    min_price: int
    dishes: list[Dish]


class Line(Dish):
    quantity: int


class Result(BaseModel):
    error: str | None = None
    restaurants: list[Restaurant] | None = None
    dishes: list[Dish] | None = None
    items: list[Line] | None = None
    total: int | None = None
    address: str | None = None
    confirmation_id: str | None = None
    expires_at: float | None = None
    requires_second_confirmation: bool = False
    order_id: str | None = None
    status: str | None = None


auth = ContextVar("token", default="")
db = os.environ.get("TWIGGY_DB", "twiggy.sqlite")


@contextmanager
def transaction():
    conn = sqlite3.connect(db, timeout=10)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


with transaction() as c:
    c.executescript(
        """CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,state TEXT);
    CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,uid INTEGER REFERENCES users(id),expires REAL);"""
    )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session(c, uid):
    token = secrets.token_urlsafe(32)
    c.execute(
        "INSERT INTO sessions VALUES(?,?,?)", (digest(token), uid, time.time() + 86400)
    )
    return {"token": token}


def create(p, email=None, password=None):
    with transaction() as c:
        state = dict(
            profile=p.model_dump(), cart={}, orders={}, preview=None, chat=None
        )
        uid = c.execute(
            "INSERT INTO users(email,password,state) VALUES(?,?,?)",
            (email, password, json.dumps(state)),
        ).lastrowid
        return session(c, uid)


def identify(c):
    return c.execute(
        "SELECT id,state FROM users JOIN sessions ON users.id=sessions.uid WHERE hash=? AND expires>?",
        (digest(auth.get()), time.time()),
    ).fetchone()


@contextmanager
def user():
    with transaction() as c:
        row = identify(c)
        if not row:
            raise ValueError("Session expired")
        u = json.loads(row[1])
        yield u
        updated = json.dumps(u)
        if updated != row[1]:
            c.execute("UPDATE users SET state=? WHERE id=?", (updated, row[0]))


def compatible(d, diet, banned):
    return (
        diet == "nonveg"
        or d["veg_type"] == "veg"
        and (diet != "jain" or d["jain_friendly"])
        or diet == "eggetarian"
        and d["veg_type"] == "egg"
    ) and not set(banned).intersection(d["allergens"])


def travel(r, p):
    a, b = cities[p["city"]] if p["lat"] is None else (p["lat"], p["lng"])
    km = 111 * math.hypot(a - r["lat"], (b - r["lng"]) * math.cos(math.radians(a)))
    return math.ceil(km * 2)


def eligible(d, p):
    r = R[d["restaurant_id"]]
    return (
        r["city"] == p["city"]
        and r["is_open"]
        and compatible(d, p["diet"], p["allergens"])
    )


def timed(d, p):
    return dict(d, eta_minutes=d["prep_minutes"] + travel(R[d["restaurant_id"]], p))


mcp = FastMCP(
    "Twiggy",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/mcp",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)
err = lambda message: Result(error=message)


@mcp.tool()
def search_restaurants(
    query: str = "",
    dish_id: str = "",
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int | None = None,
    min_spice: int = 0,
    max_spice: int = 5,
    diet: Diet = "nonveg",
    exclude_allergens: list[str] = [],
    city: str = "",
    max_price_band: int = 4,
    open_now: bool = False,
) -> Result:
    """Search open local restaurants and matching dishes. max_eta in minutes, max_price per dish in INR. Spice runs from 0 to 5 and price_band from 1 to 4. open_now keeps restaurants inside their listed hours. Profile rules always apply."""
    with user() as u:
        p = u["profile"]
    groups = {}
    for d in ([D[dish_id]] if dish_id in D else [] if dish_id else D.values()):
        r = R[d["restaurant_id"]]
        if not eligible(d, p) or (city and city.lower() != r["city"].lower()):
            continue
        if cuisine.lower() not in r["cuisine"].lower() or r["rating"] < min_rating:
            continue
        if r["price_band"] > max_price_band or open_now and not within_hours(r):
            continue
        if query.lower() not in " ".join([d["name"], r["name"], r["cuisine"]]).lower():
            continue
        if (
            veg
            and d["veg_type"] != "veg"
            or not compatible(d, diet, map(normalize, exclude_allergens))
        ):
            continue
        if not min_spice <= d["spice_level"] <= max_spice or d["price"] > min(
            p["budget"], max_price if max_price is not None else p["budget"]
        ):
            continue
        item = timed(d, p)
        if max_eta is None or item["eta_minutes"] <= max_eta:
            groups.setdefault(r["id"], []).append(item)
    return Result(
        restaurants=[
            Restaurant(
                **R[k],
                open_now=within_hours(R[k]),
                dishes=v,
                min_price=min(i["price"] for i in v),
                eta_minutes=min(i["eta_minutes"] for i in v),
            )
            for k, v in groups.items()
        ]
    )


@mcp.tool()
def get_menu(restaurant_id: str) -> Result:
    """Local menu filtered for profile diet and allergies. Check prices against remaining budget."""
    with user() as u:
        p = u["profile"]
    r = R.get(restaurant_id)
    if not r or r["city"] != p["city"] or not r["is_open"]:
        return err("Closed or unavailable here")
    return Result(
        dishes=[
            timed(d, p)
            for d in D.values()
            if d["restaurant_id"] == restaurant_id and eligible(d, p)
        ]
    )


def summary(u, **extra):
    lines = [dict(timed(D[k], u["profile"]), quantity=q) for k, q in u["cart"].items()]
    return Result(
        items=lines,
        total=sum(i["price"] * i["quantity"] for i in lines),
        address=u["profile"]["address"],
        **extra,
    )


def spending_limit(u):
    """A closed group basket uses the budget its host set. Everything else uses the profile."""
    return u.get("group_cart") and u.get("group_budget") or u["profile"]["budget"]


def hosting(u):
    return u.get("until", 0) > time.time()


def preferences(u):
    """Count exact repeat baskets and individual dishes, breaking ties by recency."""
    from collections import Counter

    baskets = Counter()
    dishes = Counter()
    cuisines = Counter()
    recent = {}
    p = u["profile"]
    for oid, o in reversed(u["orders"].items()):
        if o.get("cancelled") or o.get("group"):
            continue
        items = o["cart"]
        if not all(eligible(D[k], p) for k in items):
            continue
        if sum(D[k]["price"] * n for k, n in items.items()) > p["budget"]:
            continue
        signature = tuple(sorted(items.items()))
        baskets[signature] += 1
        recent.setdefault(signature, oid)
        dishes.update(items.keys())
        cuisines[R[D[next(iter(items))]["restaurant_id"]]["cuisine"]] += 1
    if not baskets:
        return {}
    best, count = baskets.most_common(1)[0]
    return dict(
        usual=recent[best],
        latest=next(iter(recent.values())),
        times=count,
        favourite=D[dishes.most_common(1)[0][0]]["name"],
        cuisine=cuisines.most_common(1)[0][0],
        dishes=dict(dishes),
        cuisines=dict(cuisines),
        label=", ".join(f"{n} × {D[k]['name']}" for k, n in best),
    )


@mcp.tool()
def view_cart() -> Result:
    """Current basket and total in INR."""
    with user() as u:
        return summary(u)


@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = Field(default=1, ge=0, le=99, strict=True),
    mode: Literal["add", "set", "replace"] = "add",
    replace_id: str = "",
    repeat_order_id: str = "",
) -> Result:
    """Add units, set absolute quantity (zero removes), or atomically replace replace_id. One restaurant per cart. To restore a personal order into an empty basket, pass repeat_order_id and its first dish_id."""
    with user() as u:
        if hosting(u):
            return err("Finish or close your group basket first.")
        if repeat_order_id:
            o = u["orders"].get(repeat_order_id)
            if (
                not o
                or o.get("cancelled")
                or o.get("group")
                or dish_id not in o["cart"]
            ):
                return err("No eligible personal order found.")
            if u["cart"]:
                return err("Clear the current basket before repeating an order.")
            if not all(eligible(D[k], u["profile"]) for k in o["cart"]):
                return err("This order no longer matches your profile.")
            restored = summary(dict(u, cart=o["cart"]))
            if restored.total > u["profile"]["budget"]:
                return err("That order exceeds your budget.")
            u.update(
                cart=o["cart"].copy(),
                chat=None,
                preview=None,
                filters={},
                group_cart=False,
            )
            return restored
        d = D.get(dish_id)
        cart = u["cart"].copy()
        if not d or not eligible(d, u["profile"]):
            return err("Unavailable or conflicts with your diet or allergies.")
        if mode == "replace":
            if replace_id not in cart:
                return err("Item to replace is missing.")
            del cart[replace_id]
        n = quantity + (cart.get(dish_id, 0) if mode != "set" else 0)
        if n > 99:
            return err("Maximum 99 per dish.")
        if n:
            cart[dish_id] = n
        else:
            cart.pop(dish_id, None)
        if len({D[k]["restaurant_id"] for k in cart}) > 1:
            return err("Finish or clear your current restaurant first.")
        result = summary(dict(u, cart=cart))
        if result.total > spending_limit(u):
            return err(f"₹{result.total} exceeds your saved budget. Cart unchanged.")
        if not cart:
            u.update(filters={}, group_cart=False)
        u.update(cart=cart, preview=None, chat=None)
        return result


@mcp.tool()
def preview_order() -> Result:
    """Show this preview to the user. Ask for yes before placing. Expires in five minutes."""
    with user() as u:
        if hosting(u):
            return err("Finish or close your group basket first.")
        if not u["cart"]:
            return err("Your basket is empty.")
        u["chat"] = None
        u["preview"] = dict(
            confirmation_id=secrets.token_urlsafe(24), expires_at=time.time() + 300
        )
        return summary(
            u, **u["preview"], requires_second_confirmation=summary(u).total > 2000
        )


states = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def status(o):
    return (
        "CANCELLED"
        if o.get("cancelled")
        else states[min(4, int(max(0, time.time() - o["created"]) // 30))]
    )


@mcp.tool()
def place_order(confirmation_id: str) -> Result:
    """Only after explicit yes. Above INR 2000 ask again and use the newly returned ID after a second yes."""
    with user() as u:
        v = u["preview"]
        if (
            not v
            or v["expires_at"] <= time.time()
            or not hmac.compare_digest(
                v["confirmation_id"].encode(), confirmation_id.encode()
            )
        ):
            return err("Invalid or expired confirmation. Request a fresh preview.")
        s = summary(u)
        if (
            not s.items
            or s.total > spending_limit(u)
            or not all(eligible(D[k], u["profile"]) for k in u["cart"])
        ):
            return err("Order no longer available.")
        u["chat"] = None
        if s.total > 2000 and not v.get("again"):
            v.update(again=True, confirmation_id=secrets.token_urlsafe(24))
            return summary(
                u,
                requires_second_confirmation=True,
                confirmation_id=v["confirmation_id"],
                expires_at=v["expires_at"],
            )
        oid = secrets.token_hex(8)
        u["orders"][oid] = dict(
            created=time.time(),
            cart=u["cart"],
            profile=u["profile"],
            group=u.get("group_cart", False),
        )
        u.update(cart={}, preview=None, group_cart=False, filters={})
        return s.model_copy(update=dict(order_id=oid, status="PLACED"))


def order(oid, cancel=False):
    with user() as u:
        oid = oid or next(reversed(u["orders"]), None)
        o = u["orders"].get(oid)
        if not o:
            return err("No matching order.")
        if cancel:
            if status(o) not in states[:2]:
                return err("Cancellation window has closed.")
            o["cancelled"] = True
        return summary(o, order_id=oid, status=status(o))


@mcp.tool()
def track_order(order_id: str = "") -> Result:
    """Track by ID or get latest order and items."""
    return order(order_id)


@mcp.tool()
def cancel_order(order_id: str) -> Result:
    """Cancel a placed or accepted order by ID."""
    return order(order_id, True)
