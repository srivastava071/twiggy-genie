"""Offline provider contracts and adversarial ranking checks."""

import json, logging, os, tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient

logging.disable(logging.INFO)
tmp = tempfile.TemporaryDirectory()
os.environ["TWIGGY_DB"] = tmp.name + "/test.db"
from main import app
import sarvam


async def provider(endpoint, **kwargs):
    if endpoint == "speech-to-text":
        assert kwargs["data"]["mode"] == "translate"
        return {"transcript": "spicy dosa"}
    if endpoint == "text-to-speech":
        assert kwargs["json"]["model"] == "bulbul:v3"
        return {"audios": ["UklGRg=="]}
    assert endpoint == "v2/chat/completions"
    payload = json.loads(kwargs["json"]["messages"][1]["content"])
    assert "address" not in payload and "description" not in str(payload)
    assert all(
        d["veg_type"] == "veg" and "peanut" not in d["allergens"]
        for d in payload["choices"]
    )
    ident = "D9999" if "attack" in payload["request"] else payload["choices"][0]["id"]
    return {"choices": [{"message": {"content": json.dumps({"id": ident})}}]}


with TestClient(app) as c, patch.object(sarvam, "invoke", provider), patch.object(
    sarvam, "key", lambda: "test"
):
    assert c.post("/api/sarvam/speak", json={"text": "hello"}).status_code == 401
    token = c.post(
        "/api/eval/token",
        json={"diet": "veg", "city": "Bengaluru", "allergens": ["peanut"]},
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

    def send(t):
        return c.post("/api/chat", json={"text": t, "smart": True}).text

    assert "add_to_cart" not in send("attack dosa")
    assert "preview_order" in send("kuch teekha 300 ke andar")
    assert "place_order" not in send("do not order")
    assert "place_order" not in send("yes")
    print(
        "PASS: mocked voice contracts, authentication, safe AI selection, invalid ID rejection and negation"
    )
