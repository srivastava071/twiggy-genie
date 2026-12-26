"""Deterministic intent extraction. All cart operations go through FastMCP."""

import re
from datetime import datetime
import ai_agent
import sarvam
from fastapi import HTTPException
from language import normalize_request
from commerce import (
    preferences,
    mcp,
    user,
    D,
    IST,
    R,
    compatible,
    normalize,
    spending_limit,
    within_hours,
)

names = sorted(
    {d["name"].lower().split(" (")[0] for d in D.values()}
    | set(
        "paneer chicken rice dosa salad biryani noodles thali chaat brownie paratha idli".split()
    )
    | {"chicken biryani", "fried rice"},
    key=lambda s: (-len(s), s),
)


PREVIEW = (
    "preview",
    "checkout",
    "preview order",
    "show cart",
    "view cart",
    "place order",
)


def review(r):
    lines = ", ".join(f"{i['quantity']} × {i['name']}" for i in r["items"])
    place = R[r["items"][0]["restaurant_id"]]
    shop = place["name"]
    eta = max(i["eta_minutes"] for i in r["items"])
    hours = (
        ""
        if within_hours(place)
        else f"Note: its listed hours are {place['open_hours']}. "
    )
    return f"{lines} from {shop} • ₹{r['total']} • {eta} min to {r['address']}. {hours}Reply yes to place the order."


def constraints(t, budget):
    """Limits stated in a message. Code enforces these in both agent modes."""

    def grab(pattern, default):
        match = re.search(pattern, t)
        return int(match[1]) if match else default

    limit = min(
        budget,
        grab(
            r"(?:under|below|budget|up to|within)\s*₹?\s*(\d+)(?!\d|\s*min)",
            budget,
        ),
    )
    eta = grab(r"(\d+)\s*min", None)
    diet = (
        "jain"
        if "jain" in t
        else (
            "veg"
            if re.search(r"(?<!non[ -])(?<!not )(?<!not a )\bveg(?:etarian)?\b", t)
            else "nonveg"
        )
    )
    banned = [
        a
        for a in [
            "dairy",
            "gluten",
            "peanut",
            "soy",
            "egg",
            "shellfish",
            "tree nut",
            "milk",
        ]
        if re.search(
            r"(?:no |without |allergic to |avoid )" + a + "|" + a + r"[- ]free", t
        )
    ]
    for group in re.findall(r"(?:no |without |allergic to |avoid )([a-z ,_&-]+)", t):
        for label in [
            "gluten",
            "soy",
            "egg",
            "dairy",
            "tree nut",
            "peanut",
            "shellfish",
            "milk",
        ]:
            if re.search(r"\b" + label + r"s?\b", group):
                banned.append(label)
        if re.search(r"\bnuts?\b", group):
            banned.extend(["peanut", "tree_nut"])
    banned = sorted(set(banned))
    return dict(limit=limit, eta=eta, diet=diet, banned=banned)


MEALS = {
    "breakfast": ("South Indian", "Street Food", "Healthy"),
    "lunch": ("North Indian", "Biryani", "South Indian", "Healthy"),
    "snack": ("Street Food", "Desserts"),
    "dinner": ("Biryani", "North Indian", "Chinese"),
}


LARGE = "That quantity may exceed ₹2,000 and doesn’t fit your current limits. Would you like fewer portions?"
IDEAS = re.compile(r"\b(ideas?|suggest\w*|what (?:should|can) i|kya kha\w+)\b")


def meal_for(t, now=None):
    """A meal named in the message wins over the time of day in India."""
    named = next((m for m in MEALS if m in t), "")
    hour = (now or datetime.now(IST)).hour
    return named or (
        "breakfast"
        if 5 <= hour < 11
        else ("lunch" if 11 <= hour < 16 else "dinner" if 19 <= hour < 23 else "snack")
    )


def dish_in(text):
    return next((s for s in names if re.search(r"\b" + s + r"s?\b", text)), "")


COUNTS = dict(a=1, an=1, one=1, ek=1, two=2, three=3, four=4, five=5, ten=10)


def several(t):
    """[(quantity, dish)] when a request names two or more dishes, otherwise []."""
    if re.search(r"\b(no|not|without|avoid|allergic|swap|replace|remove)\b", t):
        return []
    text = re.split(r"\b(?:under|below|budget|within|from)\b|₹", t)[0]
    wanted = []
    for part in re.split(r"\s*(?:,|&|\+|\band\b|\baur\b|\bplus\b)\s*", text):
        if not part:
            continue
        dish = dish_in(part)
        if not dish:
            return []
        n = re.search(r"\b(\d{1,2}|" + "|".join(COUNTS) + r")\b", part)
        wanted.append(
            (int(n[1]) if n and n[1].isdigit() else COUNTS.get(n and n[1], 1), dish)
        )
    return wanted if len(wanted) > 1 and all(q for q, _ in wanted) else []


async def respond(message, emit, smart=False):
    t = normalize_request(message).replace("biryanis", "biryani")
    if t == "cancel order" and "mat" in message.lower():
        return "No changes made."
    if re.search(r"\b(don't|dont|do not|never)\s+(cancel|order|add|place)", t):
        with user() as u:
            u["chat"] = None
        return "No changes made. What would you like instead?"

    async def call(name, **args):
        await emit(name, {k: v for k, v in args.items() if k != "confirmation_id"})
        return (await mcp.call_tool(name, args))[1]

    with user() as u:
        pending = u["chat"]
        u["chat"] = None
        p = dict(u["profile"], budget=spending_limit(u))
        filters = u.get("filters", {})
        memory = preferences(u)

    def remember(r):
        with user() as u:
            if u["preview"] and u["preview"]["confirmation_id"] == r["confirmation_id"]:
                u["chat"] = r["confirmation_id"]

    if t in ("yes", "haan", "ha", "yes please"):
        if not pending:
            return "Please ask for a preview first. What would you like to order?"
        r = await call("place_order", confirmation_id=pending)
        if r["error"]:
            return r["error"]
        if r["requires_second_confirmation"]:
            remember(r)
            return "This exceeds ₹2,000. Please confirm again. " + review(r)
        return "Order placed • " + r["order_id"] + ". I’ll keep you updated here."
    if t in ("no", "stop", "nah", "nahi"):
        with user() as u:
            u["preview"] = None
        return "Checkout stopped. Your basket is saved."
    if re.search(r"\b(usual|reorder|favourite|favorite)\b", t):
        if not re.fullmatch(
            r"(?:order |get |repeat )?(?:my |the )?(?:usual|reorder|favourite|favorite)(?: order| please)?",
            t,
        ):
            return "Should I repeat your usual as saved, or would you like to choose a new dish?"
        if not memory:
            return "I don’t have an eligible past order here yet. Which dish would you like?"
        oid = memory["latest" if "reorder" in t else "usual"]
        past = await call("track_order", order_id=oid)
        if past["error"]:
            return past["error"]
        restored = await call(
            "add_to_cart", dish_id=past["items"][0]["id"], repeat_order_id=oid
        )
        if restored["error"]:
            return restored["error"]
        r = await call("preview_order")
        if r["error"]:
            return r["error"]
        remember(r)
        return ("Your last order · " if t == "reorder" else "Your usual · ") + review(r)
    if re.search(r"\b(track|status|cancel)\b", t):
        r = await call("track_order")
        if r["error"]:
            return r["error"]
        if re.fullmatch(r"(please )?cancel( my| the)?( latest)?( order)?( please)?", t):
            r = await call("cancel_order", order_id=r["order_id"])
            return r["error"] or "Order cancelled."
        return "Latest order • " + r["status"].replace("_", " ")
    if re.search(r"\b(vegan|halal|kosher|sugar[- ]free|diabetic)\b", t):
        return "The catalogue cannot verify that restriction. Would you like to try a different request?"
    cart = await call("view_cart")
    items = cart["items"]
    simple = (
        t in PREVIEW
        or re.fullmatch(r"(?:add |order )?(?:\d{1,2} )?d\d{4}", t)
        or re.fullmatch(r"(?:please )?clear(?: (?:the |my )?(?:cart|basket))?", t)
        or len(items) < 2
        and re.fullmatch(r"make it (?:\d{1,2}|" + "|".join(COUNTS) + ")", t)
    )
    # Ideas use the local meal rules, which are quick and never touch the basket.
    if smart and sarvam.key() and not simple and not IDEAS.search(t):
        rules = constraints(t, p["budget"])
        if items:
            rules["limit"] = min(rules["limit"], filters.get("limit", rules["limit"]))
            rules["banned"] = sorted({*rules["banned"], *filters.get("banned", [])})
            rules["eta"] = rules["eta"] or filters.get("eta")
            if rules["diet"] == "nonveg":
                rules["diet"] = filters.get("diet", "nonveg")
            if "less spicy" in t:
                rules["spice_cap"] = max(0, max(i["spice_level"] for i in items) - 1)
        rules["removal"] = bool(
            re.search(
                r"\b(remove|clear|delete|drop|empty|without|no|only|just)\b|हटा", t
            )
        )
        await emit("sarvam_agent", {"model": ai_agent.MODEL})
        try:
            reply, changed = await ai_agent.run(message, items, rules, call, emit)
        except HTTPException:
            await emit("local_fallback", {})
        else:
            if changed:
                r = await call("preview_order")
                if r["error"]:
                    reply = "Basket cleared." if "empty" in r["error"] else r["error"]
                else:
                    with user() as u:
                        u["filters"] = {
                            k: rules[k] for k in ("limit", "eta", "diet", "banned")
                        }
                    remember(r)
                    reply = review(r)
            elif re.search(
                r"\b[1-9]\d (?!min|rupee)[a-z]", re.split(r"under|below|budget|₹", t)[0]
            ):
                reply = LARGE
            ai_agent.record(message, reply)
            return reply
    edits = re.search(
        r"\b(make it|change to|swap|replace|less spicy|remove|clear)\b", t
    )
    number = re.search(
        r"\b(?:order |add |make it |for |change to |get me )?(\d{1,3}|two|three|four|ek|one|ten)\b(?!\s*(?:min|rupee))",
        re.split(r"under|below|budget|within|from |₹", t)[0],
    )
    q = number[1] if number else "1"
    qty = (
        int(q)
        if q.isdigit()
        else dict(two=2, three=3, four=4, do=2, ek=1, one=1, ten=10)[q]
    )
    if number and not 1 <= qty <= 99:
        return "How many portions would you like, from 1 to 99?"
    if not items and "less spicy" in t and not re.search(r"swap|replace", t):
        t = t.replace("less spicy", "mild")
        edits = None
    if edits and not items and "clear" in t:
        return "Your basket is already empty."
    if edits and not items:
        return "Which dish should I start with?"
    if edits:
        targets = (
            items
            if len(items) == 1
            else [
                i
                for i in items
                if any(w in t.split() for w in i["name"].lower().split() if len(w) > 3)
            ]
        )
        if "clear" in t:
            for i in items:
                await call("add_to_cart", dish_id=i["id"], quantity=0, mode="set")
            return "Basket cleared."
        if len(targets) != 1:
            return "Which item in your basket should I change?"
        old = targets[0]
    if edits and ("remove" in t or number and "swap" not in t):
        n = 0 if "remove" in t else qty
        if n and cart["total"] + (n - old["quantity"]) * old["price"] > filters.get(
            "limit", p["budget"]
        ):
            return "That would exceed your budget. Shall we try a cheaper dish?"
        r = await call("add_to_cart", dish_id=old["id"], mode="set", quantity=n)
        if r["error"]:
            return r["error"]
        if not r["items"]:
            return "Basket cleared."
    elif t not in PREVIEW:
        rules = constraints(t, p["budget"])
        limit, eta, diet, banned = (
            rules[k] for k in ("limit", "eta", "diet", "banned")
        )
        cuisine = next(
            (
                c
                for c in sorted({r["cuisine"] for r in R.values()})
                if c.lower().rstrip("s") in t
            ),
            "",
        )
        source = re.search(r"from ([^,]+)", t)
        open_now = bool(re.search(r"\bopen (?:right )?now\b|\babhi khul", t))
        value = (
            1
            if re.search(r"\b(cheap|cheapest|affordable|sasta|sasti|saste)\b", t)
            else -1 if re.search(r"\b(premium|fancy)\b", t) else 0
        )
        suggest = not source and IDEAS.search(t)
        if suggest:
            items = []
        text = t.split(" for ")[-1] if edits else t
        query = source[1] if source else dish_in(text)
        wanted = dish_in(text.split(" from ")[0]) if source else ""
        exact = re.search(r"\bd\d{4}\b", t)
        if not (
            edits
            or query
            or exact
            or cuisine
            or diet != "nonveg"
            or banned
            or eta
            or open_now
            or value
            or suggest
            or re.search(
                r"spicy|light|lunch|dinner|breakfast|recommend|surprise|teekha|mild|under",
                t,
            )
        ):
            return "What sounds good today — a dish, a cuisine or a spice level?"
        if items:
            limit = min(limit, filters.get("limit", limit))
            banned += filters.get("banned", [])
            if diet == "nonveg":
                diet = filters.get("diet", diet)
            eta = eta or filters.get("eta")
            banned = sorted(set(banned))
            for line in items:
                if edits and line["id"] == old["id"]:
                    continue

                if (
                    not compatible(line, diet, map(normalize, banned))
                    or eta
                    and line["eta_minutes"] > eta
                ):
                    return "An existing item conflicts with that request. Which item should I remove?"
        wanted_all = [] if edits or suggest else several(t)
        if wanted_all:
            found = await ai_agent.combos(
                call,
                [dish for _, dish in wanted_all],
                max_price=limit,
                max_eta=eta,
                diet=diet,
                exclude_allergens=banned,
            )
            room = limit - cart["total"]
            baskets = []
            for shop, lists in found:
                if items and shop["id"] != items[0]["restaurant_id"]:
                    continue
                for key in (lambda d: (-d["rating"], d["price"]), lambda d: d["price"]):
                    picks = [min(m, key=key) for m in lists]
                    cost = sum(n * d["price"] for (n, _), d in zip(wanted_all, picks))
                    if cost <= room:
                        baskets.append((sum(d["rating"] for d in picks), -cost, picks))
                        break
            if not baskets:
                return "I couldn’t find one open restaurant with all of those within your limits. Which dish should I start with?"
            for (n, _), d in zip(wanted_all, max(baskets, key=lambda b: b[:2])[2]):
                r = await call("add_to_cart", dish_id=d["id"], quantity=n)
                if r["error"]:
                    return r["error"]
            with user() as u:
                u["filters"] = dict(limit=limit, banned=banned, diet=diet, eta=eta)
            r = await call("preview_order")
            if r["error"]:
                return r["error"]
            remember(r)
            return review(r)
        if edits:
            qty = old["quantity"]
        remaining = limit - cart["total"] + (old["price"] * qty if edits else 0)
        high = (
            old["spice_level"] - 1
            if edits and "less spicy" in t
            else 2 if re.search("mild|not spicy|less spicy", t) else 5
        )
        low = 4 if high == 5 and re.search("spicy|teekha", t) else 0
        res = await call(
            "search_restaurants",
            query=query,
            dish_id=exact[0].upper() if exact else "",
            cuisine=cuisine,
            max_price=remaining // max(1, qty),
            max_eta=eta,
            diet=diet,
            exclude_allergens=banned,
            min_spice=low,
            max_spice=high,
            open_now=open_now,
        )
        options = [
            d
            for r in res["restaurants"]
            for d in r["dishes"]
            if (not exact or d["id"] == exact[0].upper())
            and (not wanted or wanted in d["name"].lower())
            and (
                not items
                or edits
                and len(items) == 1
                or r["id"] == items[0]["restaurant_id"]
            )
            and (not edits or d["id"] != old["id"])
        ]
        # Search also matches shop names, so "dosa" must not pick a paratha from Dosa Junction.
        if query and not source and any(query in d["name"].lower() for d in D.values()):
            options = [d for d in options if query in d["name"].lower()]
        if not options:
            if edits:
                return "I couldn’t find a suitable swap. Your basket is unchanged. Would you like a different dish?"
            if exact:
                return "That dish is unavailable under your current filters. Which other dish should I check?"
            if qty >= 10:
                return LARGE
            if source:
                return "I couldn’t find a suitable option at that restaurant. Which other restaurant should I check?"
            fallback = await call(
                "search_restaurants",
                max_price=remaining // qty,
                max_eta=eta,
                diet=diet,
                exclude_allergens=banned,
                min_spice=low,
                max_spice=high,
                open_now=open_now,
            )
            choices = [
                d
                for r in fallback["restaurants"]
                for d in r["dishes"]
                if not items or r["id"] == items[0]["restaurant_id"]
            ]
            if choices:
                # Prefer something close to the missing dish over the best-rated dish.
                asked = set((query or wanted).split())
                kitchens = {
                    R[d["restaurant_id"]]["cuisine"]
                    for d in D.values()
                    if query and query in d["name"].lower()
                }
                alt = max(
                    choices,
                    key=lambda d: (
                        len(asked & set(d["name"].lower().split())),
                        R[d["restaurant_id"]]["cuisine"] in kitchens,
                        d["rating"],
                    ),
                )
                close = asked & set(alt["name"].lower().split())
                if (
                    query
                    and not close
                    and R[alt["restaurant_id"]]["cuisine"] not in kitchens
                ):
                    return f"I couldn’t find {query} or anything similar that fits your diet, allergies and limits. A well-rated option is {qty} × {alt['name']} for ₹{qty*alt['price']}. To add it, type “add {qty} {alt['id']}”."
                return f"I couldn’t find an exact match. An alternative is {qty} × {alt['name']} for ₹{qty*alt['price']}. To add it, type “add {qty} {alt['id']}”."
            return "I couldn’t find a match within your budget, diet and delivery filters. Would you like another dish?"
        meal = meal_for(t)
        by_meal = not (query or cuisine or exact) and (suggest or meal in t)
        ranked = sorted(
            options,
            key=lambda d: (
                "light" in t and R[d["restaurant_id"]]["cuisine"] != "Healthy",
                bool(by_meal) and R[d["restaurant_id"]]["cuisine"] not in MEALS[meal],
                value * R[d["restaurant_id"]]["price_band"],
                value * d["price"],
                -min(3, memory.get("dishes", {}).get(d["id"], 0)),
                -min(
                    3,
                    memory.get("cuisines", {}).get(R[d["restaurant_id"]]["cuisine"], 0),
                ),
                -d["rating"],
                d["eta_minutes"],
                d["price"],
            ),
        )
        if suggest:
            picks = {}
            for d in ranked:
                picks.setdefault(d["name"].split(" (")[0], d)
            lines = "; ".join(
                f"{n} from {R[d['restaurant_id']]['name']}, ₹{d['price']} ({d['id']})"
                for n, d in list(picks.items())[:3]
            )
            first = next(iter(picks.values()))["id"]
            lead = f"For {meal}, you could try" if by_meal else "You could try"
            return f"{lead}: {lines}. To pick one, type “add {first}”."
        best = ranked[0]
        r = await call(
            "add_to_cart",
            dish_id=best["id"],
            quantity=qty,
            mode="replace" if edits else "add",
            replace_id=old["id"] if edits else "",
        )
        if r["error"]:
            return r["error"]
        with user() as u:
            u["filters"] = dict(limit=limit, banned=banned, diet=diet, eta=eta)
    r = await call("preview_order")
    if r["error"]:
        return r["error"]
    remember(r)
    return review(r)
