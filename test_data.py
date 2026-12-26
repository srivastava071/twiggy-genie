"""Compare what the API returns with the challenge files, field by field."""

import itertools, json, logging, os, tempfile
from datetime import datetime
from pathlib import Path

logging.disable(logging.INFO)
tmp = tempfile.TemporaryDirectory()
os.environ.update(FAST_EVAL="1", TWIGGY_DB=tmp.name + "/data.sqlite")
from fastapi.testclient import TestClient
from main import app
from commerce import within_hours


def raw(name):
    return json.loads((Path(__file__).parent / "data" / name).read_text("utf8"))


shops = {r["id"]: r for r in raw("restaurants.json")}
menus = {}
for dish in raw("dishes.json"):
    menus.setdefault(dish["restaurant_id"], []).append(dish)
diets = {
    "veg": lambda d: d["veg_type"] == "veg",
    "jain": lambda d: d["veg_type"] == "veg" and d["jain_friendly"],
    "eggetarian": lambda d: d["veg_type"] in ("veg", "egg"),
    "nonveg": lambda d: True,
}

at = lambda h, m=0: datetime(2026, 12, 26, h, m)
day, night = {"open_hours": "10:00-23:00"}, {"open_hours": "18:00-02:00"}
assert [within_hours(day, at(h)) for h in (9, 10, 22, 23)] == [0, 1, 1, 0]
assert [within_hours(night, at(h)) for h in (17, 18, 23, 1, 2)] == [0, 1, 1, 1, 0]

with TestClient(app) as c:

    def login(**profile):
        base = dict(city="Bengaluru", diet="veg", allergens=[], budget=100000)
        r = c.post("/api/eval/token", json=base | profile)
        c.headers["Authorization"] = "Bearer " + r.json()["token"]
        return dict(c.headers)

    def tool(name, **args):
        r = c.post("/api/tools/" + name, json=args)
        assert r.status_code == 200, r.text
        return r.json()

    def chat(text):
        r = c.post("/api/chat", json={"text": text})
        return "".join(json.loads(x).get("delta", "") for x in r.text.splitlines())

    seen = set()
    for city, diet, banned in itertools.product(
        sorted({r["city"] for r in shops.values()}), diets, ([], ["dairy", "soy"])
    ):
        login(city=city, diet=diet, allergens=banned)
        got = {r["id"]: r for r in tool("search_restaurants")["restaurants"]}
        want = {}
        for r in shops.values():
            if r["city"] == city and r["is_open"]:
                allowed = [
                    d
                    for d in menus[r["id"]]
                    if diets[diet](d) and not set(banned) & set(d["allergens"])
                ]
                if allowed:
                    want[r["id"]] = allowed
        assert set(got) == set(want)
        for k, dishes in want.items():
            for f in ("name", "cuisine", "rating", "open_hours", "price_band"):
                assert got[k][f] == shops[k][f]
            served = {d["id"]: d for d in got[k]["dishes"]}
            assert set(served) == {d["id"] for d in dishes}
            for d in dishes:
                assert all(served[d["id"]][f] == v for f, v in d.items())
                seen.add(d["id"])
    assert len(seen) == 25 * sum(r["is_open"] for r in shops.values())

    login()
    bands = tool("search_restaurants", max_price_band=1)["restaurants"]
    assert bands and all(r["price_band"] == 1 for r in bands)
    now = tool("search_restaurants", open_now=True)["restaurants"]
    assert all(r["open_now"] for r in now)
    assert "Reply yes" in chat("add D0013")
    chat("clear")
    assert "Reply yes" in chat("something cheap")
    item = tool("view_cart")["items"][0]
    assert shops[item["restaurant_id"]]["price_band"] == 1

    for text in ("dosa", "cheap dosa"):
        chat("clear")
        assert "Reply yes" in chat(text)
        assert "Dosa" in tool("view_cart")["items"][0]["name"]

    # Everyday phrases the local rules must understand without a model.
    chat("clear")
    assert "Reply yes" in chat("2 masala dosas and 1 idli")
    assert sorted(i["quantity"] for i in tool("view_cart")["items"]) == [1, 2]
    before = tool("view_cart")["items"]
    assert chat("dinner ideas").startswith("For dinner")
    assert tool("view_cart")["items"] == before
    assert "Order placed" not in chat("where is my order")
    chat("clear")

    # One group budget above the host's own limit. Each share keeps its own limit.
    host = login(budget=500)
    post = lambda who, status=200, **b: (
        lambda r: (r.status_code == status or print(r.text)) and r.json()
    )(c.post("/api/group", json=b, headers=who))
    code = post(host, action="start", restaurant_id="R001", budget=1000)["code"]
    add = dict(action="change", code=code, dish_id="D0001")
    assert post(host, **add)["total"] == 343
    assert post(host, 409, **add)
    guest = login(budget=500)
    assert post(guest, **add)["total"] == 686
    assert post(login(budget=500), 409, **add)
    assert post(host, action="finish", code=code) == {"closed": True}
    c.headers["Authorization"] = host["authorization"]
    assert "Reply yes" in chat("preview")
    assert "Order placed" in chat("yes")
    assert tool("add_to_cart", dish_id="D0001", quantity=2)["error"]
print("PASS every open dish, all fields, spice 0, hours, price band and group budget")
