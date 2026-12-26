"""Shared draft baskets. An invitation never grants access to a personal cart."""

import json, secrets, time
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from commerce import D, R, compatible, eligible, identify, timed, transaction, digest

router = APIRouter(prefix="/api/group")
with transaction() as c:
    c.execute("""CREATE TABLE IF NOT EXISTS parties(
      invite TEXT PRIMARY KEY, owner INTEGER UNIQUE REFERENCES users(id),
      expires REAL, draft TEXT)""")


class GroupRequest(BaseModel):
    action: Literal["start", "read", "change", "finish", "close"] = "read"
    code: str = Field(default="", max_length=80)
    restaurant_id: str = ""
    dish_id: str = ""
    delta: Literal[-1, 1] = 1
    budget: int | None = Field(default=None, gt=0, le=100000)


def check(condition, message, code=409):
    if not condition:
        raise HTTPException(code, message)


def price(items):
    return sum(D[k]["price"] * q for k, q in items.items())


def save(c, uid, u):
    c.execute("UPDATE users SET state=? WHERE id=?", (json.dumps(u), uid))


@router.get("/options")
def options():
    with transaction() as c:
        uid, state = identify(c)
        u = json.loads(state)
        p = u["profile"]
        restaurants = {
            d["restaurant_id"]
            for d in D.values()
            if eligible(d, p) and d["price"] <= p["budget"]
        }
        if u["cart"]:
            restaurants = {D[next(iter(u["cart"]))]["restaurant_id"]}
        return {
            "active": u.get("hosting") if u.get("until", 0) > time.time() else None,
            "restaurants": [
                {
                    f: R[k][f]
                    for f in ("id", "name", "cuisine", "open_hours", "price_band")
                }
                for k in sorted(restaurants)
            ],
        }


@router.post("")
def group(body: GroupRequest):
    with transaction() as c:
        uid, state = identify(c)
        me = json.loads(state)
        now = time.time()
        c.execute("DELETE FROM parties WHERE expires<=?", (now,))
        code = body.code
        if body.action == "start":
            check(me.get("until", 0) <= now, "You already have a group.")
            rid = body.restaurant_id
            check(
                rid in R
                and R[rid]["is_open"]
                and R[rid]["city"] == me["profile"]["city"],
                "Choose an open local restaurant.",
            )
            check(
                all(D[k]["restaurant_id"] == rid for k in me["cart"]),
                "Choose your basket’s restaurant.",
            )
            code = secrets.token_urlsafe(24)
            draft = {
                "rid": rid,
                "shares": {str(uid): me["cart"]},
                "revision": 0,
                "budget": body.budget or me["profile"]["budget"],
            }
            me.update(hosting=code, until=now + 3600, preview=None, chat=None)
            save(c, uid, me)
            c.execute(
                "INSERT INTO parties VALUES(?,?,?,?)",
                (digest(code), uid, me["until"], json.dumps(draft)),
            )
        row = c.execute(
            "SELECT owner,expires,draft FROM parties WHERE invite=?", (digest(code),)
        ).fetchone()
        check(row, "This group has closed or expired.", 404)
        owner, expires, raw = row
        host = json.loads(
            c.execute("SELECT state FROM users WHERE id=?", (owner,)).fetchone()[0]
        )
        draft = json.loads(raw)
        rid = draft["rid"]
        shares = draft["shares"]
        mine = shares.get(str(uid), {}).copy()
        p = host["profile"]
        guest = me["profile"]
        limit = draft.get("budget", p["budget"])

        def allowed(d, profile):
            return (
                d["restaurant_id"] == rid
                and eligible(d, p)
                and compatible(d, profile["diet"], profile["allergens"])
            )

        if body.action == "change":
            d = D.get(body.dish_id)
            check(d and d["restaurant_id"] == rid, "Unknown dish.", 422)
            n = mine.get(body.dish_id, 0) + body.delta
            check(0 <= n <= 99, "Invalid quantity.")
            if n:
                mine[body.dish_id] = n
            else:
                mine.pop(body.dish_id, None)
            if body.delta > 0:
                check(
                    allowed(d, guest),
                    "That choice conflicts with the group or your profile.",
                )
                check(
                    price(mine) <= guest["budget"], "You reached your personal budget."
                )
            if mine or uid == owner:
                shares[str(uid)] = mine
            else:
                shares.pop(str(uid), None)
            check(len(shares) <= 20, "This group is full.")
            draft["revision"] += 1

        combined = {}
        for items in shares.values():
            for k, q in items.items():
                combined[k] = combined.get(k, 0) + q
        total = price(combined)
        check(total <= limit, "That exceeds the group budget.")
        check(all(q <= 99 for q in combined.values()), "Maximum 99 per dish.")
        if body.action in ("finish", "close"):
            check(uid == owner, "Only the host can close this group.", 403)
            if body.action == "finish":
                check(combined, "Add something first.")
                for member, items in shares.items():
                    profile = json.loads(
                        c.execute(
                            "SELECT state FROM users WHERE id=?", (int(member),)
                        ).fetchone()[0]
                    )["profile"]
                    check(
                        price(items) <= profile["budget"]
                        and all(allowed(D[k], profile) for k in items),
                        "A participant’s preferences changed. Remove affected items before checkout.",
                    )
                host.update(
                    cart=combined, filters={}, group_cart=True, group_budget=limit
                )
            host.update(until=0, hosting=None, preview=None, chat=None)
            save(c, owner, host)
            c.execute("DELETE FROM parties WHERE owner=?", (owner,))
            return {"closed": True}
        if body.action == "change":
            c.execute(
                "UPDATE parties SET draft=? WHERE owner=?", (json.dumps(draft), owner)
            )
        menu = [timed(d, p) for d in D.values() if allowed(d, guest) or d["id"] in mine]
        return {
            "code": code,
            "host": uid == owner,
            "expires": expires,
            "revision": draft["revision"],
            "restaurant": R[rid]["name"],
            "city": p["city"],
            "open_hours": R[rid]["open_hours"],
            "budget": limit,
            "menu": menu,
            "mine": mine,
            "subtotal": price(mine),
            "total": total,
            "items": [
                {"name": D[k]["name"], "quantity": q, "amount": D[k]["price"] * q}
                for k, q in combined.items()
            ],
            "participants": len(shares),
        }
