import os, tempfile
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
os.environ.update(TWIGGY_DB=tmp.name + "/chat.db", FAST_EVAL="1")
from main import app
from commerce import dataset, R

with TestClient(app) as c:
    profile = dict(city="Bengaluru", diet="veg", budget=5000)
    login = dict(email="test@example.org", password="test-only-pass")
    assert c.post("/api/signup", json=dict(login, profile=profile)).status_code == 200
    assert c.post("/api/login", json=dict(login, password="wrong-pass")).status_code == 401
    token = c.post("/api/login", json=login).json()["token"]
    c.headers["Authorization"] = "Bearer " + token

    def chat(text):
        return c.post("/api/chat", json={"text": text}).text

    def cart():
        return c.post("/api/tools/view_cart", json={}).json()

    assert "place_order" not in chat("yes")
    chat("add D0001")
    chat("make it two")
    assert cart()["total"] == 686
    chat("swap the dosa for something less spicy")
    assert cart()["items"][0]["spice_level"] < 4
    assert cart()["items"][0]["quantity"] == 2
    chat("clear")
    chat("add 7 D0001")
    assert "again" in chat("yes")
    assert cart()["total"] == 2401
    assert "placed" in chat("yes")
    assert not cart()["items"]
    chat("my usual")
    assert cart()["total"] == 2401
    chat("no")
    assert "place_order" not in chat("yes")
    for r in dataset("restaurants"):
        assert "description" not in R[r["id"]]
    assert c.put("/api/profile", json=dict(profile, diet="jain")).status_code == 200
    assert not cart()["items"]
    chat("add D0001")
    assert not cart()["items"]
    print("PASS: signup, login, quantity, swap, high-value chat, reorder, refusal, injection stripping, profile edits, Jain rules")
