import asyncio, os, tempfile, threading, socket, time, logging
import httpx, uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

tmp = tempfile.TemporaryDirectory()
os.environ["TWIGGY_DB"] = tmp.name + "/test.db"
from main import app
from commerce import auth, user, D, R, states

logging.disable(logging.INFO)
sock = socket.socket()
sock.bind(("127.0.0.1", 0))
url = "http://127.0.0.1:" + str(sock.getsockname()[1])
server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)


async def check():
    async with httpx.AsyncClient(base_url=url, trust_env=False) as http:
        assert (await http.post("/mcp")).status_code == 401
        profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=5000)

        async def token():
            return (await http.post("/api/eval/token", json=profile)).json()["token"]

        a, b = await token(), await token()

        async def other(tool, **args):
            return (
                await http.post(
                    "/api/tools/" + tool,
                    json=args,
                    headers={"Authorization": "Bearer " + b},
                )
            ).json()

        http.headers["Authorization"] = "Bearer " + a
        auth.set(a)
        async with streamable_http_client(url + "/mcp", http_client=http) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                assert len(tools) == 8 and all(t.outputSchema for t in tools)

                async def call(tool, **args):
                    result = await client.call_tool(tool, args)
                    assert not result.isError, result.content
                    return result.structuredContent

                assert (await call("get_menu", restaurant_id="R001"))["dishes"]
                assert (await call("search_restaurants", query="dosa"))["restaurants"]
                for condition in (
                    lambda d: "peanut" in d["allergens"] and d["veg_type"] == "veg",
                    lambda d: d["veg_type"] == "nonveg",
                ):
                    k = next(
                        k
                        for k, d in D.items()
                        if R[d["restaurant_id"]]["city"] == "Bengaluru"
                        and R[d["restaurant_id"]]["is_open"]
                        and condition(d)
                    )
                    assert (await call("add_to_cart", dish_id=k))["error"]
                closed = next(
                    k
                    for k, d in D.items()
                    if not R[d["restaurant_id"]]["is_open"]
                    and R[d["restaurant_id"]]["city"] == "Bengaluru"
                )
                assert (await call("add_to_cart", dish_id=closed))["error"]
                assert (await call("add_to_cart", dish_id="D0001", quantity=20))[
                    "error"
                ]
                assert (await call("add_to_cart", dish_id="D0001"))["total"] == 343
                assert not (await other("view_cart"))["items"]

                async def preview():
                    return (await call("preview_order"))["confirmation_id"]

                async def place(cid):
                    return await call("place_order", confirmation_id=cid)

                stale = await preview()
                await call("add_to_cart", dish_id="D0001", quantity=6)
                assert (await place(stale))["error"]
                expired = await preview()
                with user() as u:
                    u["preview"]["expires_at"] = 0
                assert (await place(expired))["error"]
                first = await preview()
                assert (await other("place_order", confirmation_id=first))["error"]
                second = await place(first)
                assert (
                    second["requires_second_confirmation"]
                    and (await place(first))["error"]
                )
                placed = await place(second["confirmation_id"])
                oid = placed["order_id"]
                assert oid and (await place(second["confirmation_id"]))["error"]
                assert (await other("track_order", order_id=oid))["error"]
                assert (await call("cancel_order", order_id=oid))[
                    "status"
                ] == "CANCELLED"
                await call("add_to_cart", dish_id="D0001")
                oid = (await place(await preview()))["order_id"]
                for i, state in enumerate(states):
                    with user() as u:
                        u["orders"][oid]["created"] = time.time() - 30 * i
                    assert (await call("track_order", order_id=oid))["status"] == state
                assert (await call("cancel_order", order_id=oid))["error"]
        print(
            "PASS: official SDK over HTTP, eight schemas, isolation, filters, budget, expiry, edit, replay, double confirmation, lifecycle and cancellation"
        )


if __name__ == "__main__":
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        asyncio.run(check())
    finally:
        server.should_exit = True
        thread.join(5)
