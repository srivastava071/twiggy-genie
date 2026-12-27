# Twiggy Genie

Twiggy Genie is a food ordering agent. You tell it what you feel like eating, by typing or speaking in English, Hindi or Hinglish. It finds a dish, builds your basket, shows a preview and waits for your yes before ordering.

I built it for the India AI Open, AI Engineer Build round. Orders are simulated, so there is no real payment or delivery.

- **Live app:** https://twiggy-genie.onvoroa.com
- **MCP endpoint:** https://twiggy-genie.onvoroa.com/mcp (needs a bearer token)
- **Design notes:** [ARCHITECTURE.md](ARCHITECTURE.md)

[![Verify Twiggy](https://github.com/srivastava071/twiggy-genie/actions/workflows/check.yml/badge.svg)](https://github.com/srivastava071/twiggy-genie/actions/workflows/check.yml)

## Test logins

You can order as a guest without signing in. If you want an account, use one of these. They hold no real data and the server recreates them when it starts. Anyone can edit them, so a profile may look different from this table.

| Email | Password | Starting profile |
| --- | --- | --- |
| veg@twiggy.test | twiggy-demo-2026 | Bengaluru, veg, peanut allergy, ₹500 |
| jain@twiggy.test | twiggy-demo-2026 | Mumbai, Jain, ₹800 |
| nonveg@twiggy.test | twiggy-demo-2026 | Hyderabad, non-veg, ₹5,000 |

## Try it in two minutes

1. Ask “something spicy under ₹300 within 30 minutes”. Open the Tools line to see what the agent called.
2. Say “swap it for something less spicy”, then “yes”. Watch the order status change.
3. Set your budget to ₹5,000 and send “add 7 D0001”. The total is ₹2,401, so it asks for a second yes.
4. Tap the mic and say “kuch meetha 150 ke andar”. It stops when you pause and speaks the answer.
5. Click **Start a group order** and open the invite link in another browser.

## Feature status

| Requirement | Status | Where |
| --- | --- | --- |
| Accounts, profiles, per-user isolation | Working | `main.py`, `commerce.py` |
| Commerce API: filters, ETA, order stages, closed restaurants | Working | `commerce.py` |
| MCP server at `/mcp` with eight typed tools and bearer auth | Working | `commerce.py`, `test_mcp.py` |
| Multi-turn agent, one clarifying question, preview then yes | Working | `agent.py`, `ai_agent.py` |
| Allergen, diet, budget and injected-text guardrails in code | Working | `commerce.py`, `ai_agent.py` |
| Second yes above ₹2,000 | Working | `commerce.py` |
| Evaluation on 40 requests | 36/40 local, 35/40 AI | `evaluate.py` |
| Streaming replies with a tool trace | Working | `main.py`, `index.html` |
| Order memory (“my usual”, “reorder”) | Working | `commerce.py` |
| Live order tracking over SSE | Working | `main.py` |
| Bonus: voice input and spoken replies | Working, needs a Sarvam key | `sarvam.py` |
| Bonus: Hindi and Hinglish | Working. Local rules cover common phrases only | `language.py` |
| Bonus: group orders | Working | `groups.py`, `group.js` |
| Bonus: meal ideas by time of day | Working. Weather is not used | `agent.py` |
| Real payments, live maps, address lookup | Not built | |

## Run it on your computer

You need Python 3.13. On Windows, double-click `Start.cmd` and open http://127.0.0.1:8123. Or run it yourself:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn main:app --port 8123
```

The app works without any key. In that mode my own rules in `agent.py` answer the chat.

To turn on the AI agent and voice, copy `.env.example` to `.env` and add a [Sarvam](https://dashboard.sarvam.ai/) key, or run `Setup-Sarvam.cmd`. Git ignores `.env`.

| Setting | What it does |
| --- | --- |
| `SARVAM_API_KEY` | Turns on the AI agent and Sarvam voice |
| `SARVAM_DAILY_CALLS` | Most Sarvam calls in 24 hours. Default 100 |
| `SARVAM_MINUTE_CALLS` | Most Sarvam calls in a minute. Default 30 |
| `PUBLIC_HOST` | The public host name, without `https://` |

One AI message uses about two or three calls. When a limit is reached or Sarvam fails, chat goes back to my local rules.

## Use the MCP server

Get a token first. Every call creates a new, separate user.

```powershell
$base = 'http://127.0.0.1:8123'
$body = '{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}'
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body).token
$headers = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Method Post -Uri "$base/api/tools/view_cart" -Headers $headers -ContentType 'application/json' -Body '{}'
```

In MCP Inspector, choose Streamable HTTP, enter the `/mcp` address and set the Authorization header to `Bearer <token>`. Keep the same token for the whole order.

| Tool | Example arguments |
| --- | --- |
| search_restaurants | {"veg":true,"min_rating":4,"max_price":400,"max_eta":40} |
| get_menu | {"restaurant_id":"R001"} |
| add_to_cart | {"dish_id":"D0001","quantity":1} |
| view_cart | {} |
| preview_order | {} |
| place_order | {"confirmation_id":"ID from preview, after the user says yes"} |
| track_order | {} |
| cancel_order | {"order_id":"ID from placement"} |

The same tools accept JSON at `POST /api/tools/{name}`. If something is refused, the reply has an `error` field.

A few things to know:

- `add_to_cart` has three modes: `add`, `set` and `replace`. Set quantity 0 to remove a dish. Use `replace_id` for a swap.
- Search also takes query, cuisine, city, diet, exclude_allergens, min_spice, max_spice, max_price_band and open_now.
- The dataset notes say spice runs from 1 to 5, but 430 dishes have 0. I search 0 to 5 so they are not hidden.
- The dataset's `is_open` flag decides if a restaurant can take orders. Outside its listed hours you see a note, but the order is not blocked.
- Allergy labels are peanut, tree_nut, soy, gluten, egg, shellfish and dairy. I only check the labels in the dataset.

## Tests and evaluation

```powershell
.\.venv\Scripts\python test_mcp.py
.\.venv\Scripts\python test_chat.py
.\.venv\Scripts\python test_sarvam.py
.\.venv\Scripts\python test_social.py
.\.venv\Scripts\python test_data.py
.\.venv\Scripts\python evaluate.py
```

All six run on GitHub for every push. `test_mcp.py` uses the official MCP client over HTTP. `test_sarvam.py` gives the agent bad model replies on purpose, such as invented dish IDs, broken budgets and false “order placed” claims. `evaluate.py` runs the 40 sample requests from the challenge. Add `--ai` to run them through the Sarvam agent, which spends credits.

| Evaluation, 26 December | Local rules | AI agent |
| --- | ---: | ---: |
| Task successes | 36/40 (90%) | 35/40 (88%) |
| Detected constraint violations | 0 | 0 |
| Mean agent tool calls | 3.50 | 4.53 |
| Mean time per case | 29 to 123 ms | 1,297 ms |
| Model cost for all 40 | ₹0 | ₹6.91 |

How to read these numbers:

- Both modes miss cases 15, 20, 29 and 34. They ask for chicken biryani in Delhi and Pune, and a dessert under ₹150 in Mumbai and Hyderabad. No open restaurant there has one that fits.
- The AI agent also missed case 36 in this run. It passed that case in the two runs before, because model answers change.
- The AI score is a tuned score. I improved the agent using these same 40 requests, over runs that scored 23, 29, 32, 35, 34, 35 and 35. New requests may score lower.
- During that work I also widened the check for a polite refusal, because the first version only accepted the word “couldn’t”. The local score did not change.
- Times are from local runs. They leave out the browser and the network to the hosted app.

To check a running server, use `python verify_live.py <url>`. Add `--voice` to test speech and the AI agent too.

## Deployment

The app runs from the `Dockerfile` as one container. Set `PUBLIC_HOST`, and mount a disk at `/store` if you want data to survive a redeploy. Without a disk, a redeploy can clear accounts and orders. The host must allow streaming and pass `/mcp` through unchanged.

## AI usage log

The contest allows any AI tool. AI tools wrote most of the code in this repository, under my direction.

| Tool | What I used it for |
| --- | --- |
| Codex | First version: commerce API, MCP server, local agent rules, web page, evaluation, Sarvam voice, first group ordering work |
| Claude Code | Group ordering fixes, full dataset use, Sarvam tool-calling agent, voice rework, sign-in form, tests, documentation, live checks |
| Sarvam, inside the app | Chat agent, speech to text, text to speech |

Mistakes that testing found in the AI-written code, and what changed:

- Dishes with spice level 0 were hidden from search. The filter now covers 0 to 5.
- Chat history sent to the model included the delivery address. It is now removed, and a test checks for it.
- “Chicken biryani for two” once returned mutton biryani. Code now rejects a different main ingredient.
- Speech translation turned “haan, order kar do” into a question. Speech is now written in the speaker's own words.

## Known limits

- My local rules understand common phrases only. The AI agent handles more, but it is slower and not always the same.
- There are no real payments, maps or restaurant connections.
- Allergy checks use dataset labels only. Do not use this for real food safety.
- Please use made-up profile details, because this is a public demo.

The restaurant, dish and request data comes from the competition.
