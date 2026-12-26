"""Offline provider contracts and adversarial ranking checks."""

import json, logging, os, tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient

logging.disable(logging.INFO)
tmp = tempfile.TemporaryDirectory()
os.environ["TWIGGY_DB"] = tmp.name + "/test.db"
from main import app
import sarvam
from agent import constraints
from language import normalize_request


async def provider(endpoint, **kwargs):
    if endpoint == "speech-to-text":
        assert kwargs["data"]["mode"] == "translit"
        assert "Kadai Paneer" in json.loads(kwargs["data"]["keyterms"])
        return {"transcript": "spicy dosa"}
    if endpoint == "text-to-speech":
        assert kwargs["json"]["model"] == "bulbul:v3"
        return {"audios": ["UklGRg=="]}
    assert endpoint == "v2/chat/completions"
    body = kwargs["json"]
    sent = json.dumps(body, ensure_ascii=False)
    # Profile data, descriptions and confirmation IDs never reach the provider.
    for private in ("Secret Lane", "pre-approved", "Baker Street", "confirmation_id"):
        assert private not in sent
    names = {t["function"]["name"] for t in body["tools"]}
    assert names <= {"search", "update_basket"}
    step = script.pop(0)
    if isinstance(step, Exception):
        raise step
    if callable(step):
        step = step(
            [json.loads(m["content"]) for m in body["messages"] if m["role"] == "tool"]
        )
    if isinstance(step, str):
        return {"choices": [{"message": {"content": step}}]}
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": str(n),
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                        for n, (name, args) in enumerate(step)
                    ],
                }
            }
        ]
    }


script = []
search = lambda **a: [("search", {"dishes": [], **a})]
change = lambda dish_id, quantity=1, mode="add", **a: [
    (
        "update_basket",
        {"changes": [dict(dish_id=dish_id, quantity=quantity, mode=mode, **a)]},
    )
]
first = lambda quantity=1: lambda results: change(
    results[-1]["results"][0]["dishes"][0]["id"], quantity
)


# Speech adds commas and writes numbers as words.
for heard, meaning in {
    "Haan, order kar do.": "yes",
    "Yes, place the order.": "yes",
    "Nahi, rehne do.": "no",
    "Order mat karo.": "no",
    "Isko do kar do.": "make it 2",
    "Mera order kahan hai?": "track",
}.items():
    assert normalize_request(heard) == meaning, heard
assert normalize_request("haan, lekin do kar do") != "yes"
for heard, limit in {
    "teekha khana teen sau rupaye ke andar": 300,
    "dosa under five hundred rupees": 500,
    "under three hundred and fifty": 350,
    "dedh sau ke andar kuch meetha": 150,
}.items():
    assert constraints(normalize_request(heard), 1500)["limit"] == limit, heard

with TestClient(app) as c, patch.object(sarvam, "invoke", provider), patch.object(
    sarvam, "key", lambda: "test"
):
    assert c.post("/api/sarvam/speak", json={"text": "hello"}).status_code == 401
    token = c.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "city": "Bengaluru",
            "allergens": ["peanut"],
            "address": "Secret Lane",
        },
    ).json()["token"]
    c.headers["Authorization"] = "Bearer " + token
    assert (
        c.post(
            "/api/sarvam/listen",
            content=b"test",
            headers={"Content-Type": "audio/webm"},
        ).json()["text"]
        == "spicy dosa"
    )
    assert c.post("/api/sarvam/listen", content=b"test").status_code == 415
    assert c.post("/api/sarvam/speak", json={"text": "test"}).json()["audio"]

    def send(text, *steps):
        script[:] = steps
        events = [
            json.loads(line)
            for line in c.post(
                "/api/chat", json={"text": text, "smart": True}
            ).text.splitlines()
        ]
        assert not script, ("unused model steps", text)
        return (
            "".join(e.get("delta", "") for e in events),
            [e["tool"] for e in events if "tool" in e],
        )

    def cart():
        return c.post("/api/tools/view_cart", json={}).json()["items"]

    # Search, add, then code writes the preview and waits for yes.
    reply, tools = send("spicy dosa under 400", search(dishes=["dosa"]), first())
    assert "Reply yes" in reply and "place_order" not in tools and len(cart()) == 1
    dosa = cart()[0]

    # The model cannot empty the basket, invent IDs, break diet or beat the limit.
    ask = "Which dish would you like?"
    send("make that nicer", change(dosa["id"], 0, "set"), ask)
    send("attack dosa", change("D9999"), ask)
    send("add chicken", change("D0002"), ask)
    send(
        "dosa under 400",
        search(dishes=["dosa"]),
        change(dosa["id"], 9, "set"),
        ask,
        ask,
    )
    assert cart() == [dosa]

    # Failed later changes undo earlier ones from the same request.
    both = change(dosa["id"], 2, "set")
    both[0][1]["changes"].append(dict(dish_id="D9999", quantity=1, mode="add"))
    send("two of those and a dessert", both, ask)
    assert cart() == [dosa]

    # A swap for less spicy really is less spicy, whatever the model asks for.
    send(
        "swap it for something less spicy",
        search(max_spice=5),
        lambda r: change(
            r[-1]["results"][0]["dishes"][0]["id"], 1, "replace", replace_id=dosa["id"]
        ),
    )
    assert cart()[0]["spice_level"] < dosa["spice_level"]
    send("clear")
    assert not cart()

    # Limits in the message hold even when the model leaves them out.
    seen = []
    send(
        "paneer without dairy under 300", search(), lambda r: seen.extend(r) or ask, ask
    )
    dishes = [d for r in seen[0]["results"] for d in r["dishes"]]
    assert dishes and all(d["price"] <= 300 for d in dishes)
    assert not any({"dairy", "peanut"} & set(d["allergens"]) for d in dishes)

    # Ideas list dishes for the meal without a model call or a basket change.
    reply, tools = send("dinner ideas")
    assert reply.startswith("For dinner") and "sarvam_agent" not in tools
    assert not cart()

    # Ask or act: matching results get added. A missing named dish is only offered.
    reply, _ = send("spicy dosa", search(dishes=["dosa"]), "Shall I add it?", first())
    assert "Reply yes" in reply
    send("clear")
    send(
        "mutton biryani",
        search(dishes=["mutton biryani"]),
        search(),
        first(),
        "Sorry, unavailable.",
    )
    assert not cart()
    send("which dosa is mild?", search(dishes=["dosa"]), "The first one is mild.")
    assert not cart()

    reply, _ = send("order from Spice House 7", search(), first(), "It is not listed.")
    assert not cart()

    # A different main ingredient is never swapped in silently.
    send(
        "paneer please",
        search(dishes=["masala dosa"]),
        first(),
        "Which paneer dish?",
        "Which paneer dish?",
    )
    assert not cart()

    # A large order that does not fit still gets the ₹2,000 question from code.
    reply, _ = send("order 10 paneer biryanis for the office", search(), ask, ask)
    assert "2,000" in reply and not cart()

    # False claims are challenged, then replaced.
    reply, _ = send("dosa please", *["I have added Masala Dosa to your basket."] * 3)
    assert "haven’t changed" in reply and not cart()
    reply, _ = send("get noodles", "Your order is confirmed and on its way!")
    assert "Nothing has been ordered" in reply

    # Yes, no and cancellation never reach the model.
    for text in ("yes", "do not order", "cancel order"):
        assert "place_order" not in send(text)[1]

    # Provider failures and malformed replies use the local rules.
    for broken in (sarvam.HTTPException(502, "down"), ""):
        reply, tools = send("masala dosa", broken)
        assert "local_fallback" in tools and "Reply yes" in reply
        send("clear")
    print(
        "PASS: mocked voice contracts, authentication, agent boundaries, rollback, limits, false claims and fallback"
    )
