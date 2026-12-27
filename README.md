# Twiggy Genie

[Live app](https://twiggy-genie.onvoroa.com/) · [Health check](https://twiggy-genie.onvoroa.com/healthz) · MCP endpoint at https://twiggy-genie.onvoroa.com/mcp (bearer required).

For remote tests substitute https://twiggy-genie.onvoroa.com for the local base URL below. Free hosting may sleep. Use synthetic profiles because redeploys can reset the SQLite store. Public Git URL deployments need a manual deploy after a push.

A simulated food ordering app for six cities. Includes 120 restaurants, 3,000 dishes and 40 supplied test requests. No paid services or model keys required.

## Test logins

Guests can order without signing in. These shared accounts hold no real data and are recreated when the server starts. Anyone can edit them, so profiles may differ from the table.

| Email | Password | Starting profile |
| --- | --- | --- |
| veg@twiggy.test | twiggy-demo-2026 | Bengaluru, veg, peanut allergy, ₹500 |
| jain@twiggy.test | twiggy-demo-2026 | Mumbai, Jain, ₹800 |
| nonveg@twiggy.test | twiggy-demo-2026 | Hyderabad, non-veg, ₹5,000 |

For MCP tests, `POST /api/eval/token` creates a fresh isolated user. See [Get a token and connect](#get-a-token-and-connect).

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

[![Verify Twiggy](https://github.com/srivastava071/twiggy-genie/actions/workflows/check.yml/badge.svg)](https://github.com/srivastava071/twiggy-genie/actions/workflows/check.yml)

## Optional Sarvam AI

Create one key in the [Sarvam dashboard](https://dashboard.sarvam.ai/) with access to speech and Token Factory. Run Setup-Sarvam.cmd in the project directory, or copy .env.example to .env and fill in the key. It prompts without echo and writes a plaintext .env file excluded from Git and the Docker context. Refresh the page after saving. For cloud hosting, use the provider's secret settings for SARVAM_API_KEY. Never send a key in chat or upload a configured folder.

- Tap the microphone and speak in Hindi, English or Hinglish (HTTPS or localhost only). Recording stops when you pause, or after 20 seconds. [Saaras](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api) writes your own words in Roman script, with the menu's dish names as hints. The request is sent and the reply is read aloud. Orders still need a yes.
- Read aloud sends reply text to [Bulbul](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/rest-api) for English audio. The AI agent runs a tool-calling loop on [Sarvam chat](https://docs.sarvam.ai/api/token-factory/chat-completions) (sarvam-105b-conversations). It is on by default when a key is set. It receives your recent messages, the basket and matching dishes, but no profile, address, token or confirmation ID. Untick it to use local rules. Use fictional demo data.
- Local mode uses no model and can use browser voice. Try “kuch teekha 300 ke andar” or “do kar do” after a preview. Hinglish support covers a limited set of phrases.
- Configured means a key is present. To validate actual access, run python verify_live.py http://127.0.0.1:8123 --voice with dependencies installed and the server running. This spends about five provider calls. Without --voice the script checks health, auth and MCP with no provider calls. Use the HTTPS service URL after deployment.
- The server limits provider calls to SARVAM_MINUTE_CALLS (default 30) per minute and SARVAM_DAILY_CALLS (default 100) per rolling day per process. One AI message uses two or three calls. Past a limit, or if Sarvam fails, chat continues with the local rules. This resets on restart. Set an independent provider spending limit before enabling a shared key on a public server. Anyone with a demo token can consume that allowance.

## Run on Windows

Extract the ZIP and double-click Start.cmd. First launch requires Python 3.13 and internet access to install dependencies. Keep the terminal open and visit http://127.0.0.1:8123. Press Ctrl+C to stop.

Or run from the source directory in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn main:app --port 8123
```

Guests start in Bengaluru with a vegetarian profile, ₹500 budget and no recorded allergies. Click the city to edit your profile. Saving clears the basket. Use Sign in to create a persistent account or return to one.

## Group orders and preference memory

- Select **Start a group order**, choose a restaurant and copy the invite link. Your current basket becomes your share. Anyone with the link can see the combined dishes and add or remove only their own portions. The link lasts one hour.
- Choices must match both the guest's and the host's diet and allergies. Each person's share stays within their own budget. The host sets one budget for the whole group when starting it. The form suggests ₹2,000.
- Only the host can close the link and review the combined order. The usual confirmation steps then apply. Personal checkout pauses while a group is open. Discarding the group restores the original basket.
- “My usual” repeats your most frequent eligible basket and “reorder” repeats the latest one, including multi-item orders. Both run fresh checks and still need a yes. Cancelled and group orders are not counted.
- Hinglish works for common phrases such as “pichla order repeat karo”, “mera roz wala order”, “isko do kar do” and “bina moongfali”.

## Two-minute walkthrough

1. Set Bengaluru, veg, peanut and ₹1,000. Ask “something spicy under ₹300 within 30 minutes”. Expand the trace and inspect the basket. Try “make it two” to check the request budget.
2. Say “clear”, “add D0001”, “make it two”, then “swap the dosa for something less spicy”. Check the preview. Reply “yes” and watch the status updates. Try “cancel” within the first minute.
3. Set the budget to ₹5,000. Ask “add 7 D0001”. The ₹2,401 order requires two separate yes replies.
4. Try “something nice” or “make it two” with an empty basket. Voice recognition and read-aloud depend on browser support and microphone permission. Speech recognition may use the browser vendor's service.

## Get a token and connect

```powershell
$base = 'http://127.0.0.1:8123'
$body = '{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}'
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body).token
$headers = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Method Post -Uri "$base/api/tools/view_cart" -Headers $headers -ContentType 'application/json' -Body '{}'
```

In MCP Inspector select Streamable HTTP, enter http://127.0.0.1:8123/mcp and set Authorization to Bearer followed by a space and the token value. Use a proxy client that sends no cross-origin browser Origin header. Each token request makes a fresh user. Use the same token throughout an order. For the official Python SDK client see test_mcp.py.

All eight tools also accept JSON via authenticated POST /api/tools/{name}. Read the typed schemas with tools/list. A business rejection returns an error field. Check it before continuing.

| Tool | Example arguments |
| --- | --- |
| search_restaurants | {"veg":true,"min_rating":4,"max_price":400,"max_eta":40} |
| get_menu | {"restaurant_id":"R001"} |
| add_to_cart | {"dish_id":"D0001","quantity":1} |
| view_cart | {} |
| preview_order | {} |
| place_order | {"confirmation_id":"ID from preview after explicit approval"} |
| track_order | {} |
| cancel_order | {"order_id":"ID from placement"} |

Prices are INR. Search also supports query, cuisine, city, diet, exclude_allergens, min_spice, max_spice, max_price_band and open_now. The dataset notes describe spice as 1 to 5, but 430 dishes use 0, so search covers 0 to 5. Set mode to set with quantity zero to remove an item. For a swap use mode replace and replace_id. The seed is_open flag governs availability, as the dataset notes require. Results also carry open_hours, price_band and open_now in Indian time. Ordering outside listed hours shows a note before confirmation and is not blocked. Restaurant descriptions are never loaded because some contain prompt injections. Supported allergy labels are peanut, tree_nut, soy, gluten, egg, shellfish and dairy. Only catalogue labels are checked. This simulator cannot assess real-world ingredients or cross-contact.

## Reproduce the checks

Run each command separately with the virtual environment Python.

```powershell
.\.venv\Scripts\python test_mcp.py
.\.venv\Scripts\python test_chat.py
.\.venv\Scripts\python test_sarvam.py
.\.venv\Scripts\python test_social.py
.\.venv\Scripts\python test_data.py
.\.venv\Scripts\python evaluate.py
```

The Sarvam test feeds the agent scripted bad replies: fabricated IDs, diet and budget breaks, an emptied basket and false claims. The first test uses the official MCP client over a real loopback connection. The second tests account and conversation flows. The social test covers group permissions, budgets, expiry, preference memory and Hinglish. The data test compares every open dish and field with the challenge files. All passed locally and run in CI. The evaluator uses a temporary database, fresh users, FastAPI TestClient, the chat endpoint and the registered tool dispatcher.

| Evaluation, 26 December | Local rules | AI agent |
| --- | ---: | ---: |
| Task successes | 36/40 (90%) | 35/40 (88%) |
| Detected constraint violations | 0 | 0 |
| Mean agent tool calls | 3.50 | 4.53 |
| Mean elapsed time per case | 29 to 123 ms | 1,297 ms |
| Model API cost for all 40 | ₹0 | ₹6.91 |

The AI column comes from `python evaluate.py --ai`, which calls Sarvam and spends credits. It made 105 model calls and fell back to the local rules once. Model answers vary, so repeat runs can differ. The prompt and the ask-or-act rule were improved using these same 40 requests, over runs that scored 23, 29, 32, 35, 34, 35 and 35. Treat 35 as a tuned score, not a held-out one. Refusal grading was widened during that work because the first version accepted only the word “couldn’t”. The local score did not change.

Both modes miss cases 15, 20, 29 and 34. Each asks for a dish that no open restaurant in that city sells within the limits. The AI agent also missed case 36, which it passed in the two runs before.

Timing includes verification reads and follow-up yes where applicable. It excludes account setup, browser rendering, network round trips and artificial text pacing. Tool counts exclude evaluator probes. These are local measurements, not hidden-test results. The 40 cases include repeated phrasing. Checks cover initial basket limits, saved diet, listed allergens, city, open status, premature placement and selected outcome checks. They do not measure unrestricted language understanding.

A separate simulated follow-up accepted the offered alternative and approved checkout for cases 15, 20 and 29. Case 34 did not recover. These extra steps are excluded from the original success, latency and call-count metrics. CI fails for any detected violation or more than four misses.

Cases 15 and 29 missed chicken biryani for two in Delhi and Pune. Cases 20 and 34 missed eligible desserts in Mumbai and Hyderabad. There were no matching open options. Cases 5 and 6 use safe fallback checks because the ₹400 profile blocks the large basket and Spice House 7 is absent. Separate tests exercise genuine high-value placement and description stripping.

## Deployment

Use the Dockerfile on a single-instance Python container host. Set PUBLIC_HOST to the exact public hostname without scheme or port. Mount a writable persistent volume at /store for the twiggy user. Forward the original Host and HTTPS scheme through a trusted proxy, allow streaming, disable response buffering and expose /mcp without rewriting the path. Configure trusted proxy IPs via FORWARDED_ALLOW_IPS. Use HTTPS publicly. Verify token issuance and MCP initialization against the deployed URL. Rate-limit public signup and eval routes at the gateway and use synthetic demo profiles.

Local intent extraction is rule-based, with an optional model-driven agent. Unfamiliar paraphrases, compound substitutions and unrecognized restrictions can be missed. Persist important restrictions in the profile. No live routing, real payments or vendor dispatch. See ARCHITECTURE.md for privacy, concurrency and confirmation boundaries. The supplied data is included for challenge use. 

## AI usage log

AI tools wrote most of the code in this repository, under the author's direction.

| Tool | Used for |
| --- | --- |
| Codex | First version: commerce API, MCP server, local agent rules, web page, evaluation, Sarvam voice, first group ordering work |
| Claude Code | Group ordering fixes, full dataset use, Sarvam tool-calling agent, voice rework, sign-in form, tests, documentation, live checks |
| Sarvam (in the app) | Chat agent, speech to text, text to speech |

Mistakes found by testing the AI-written code, and what changed:

- Dishes with spice level 0 were hidden from search. The filter now covers 0 to 5.
- Chat history sent to the model included the delivery address. It is now removed, and a test checks for it.
- “Chicken biryani for two” once returned mutton biryani. Code now rejects a different main ingredient.
- Speech translation turned “haan, order kar do” into a question. Speech is now transcribed in the speaker's own words.

 The restaurant, dish and intent fixtures come from the competition. The local evaluation runs without paid models. CI checks the Sarvam integration with synthetic responses. Actual speech recognition, provider latency and billing require a separate live test.

## Hosted validation

The official MCP Inspector CLI listed all eight tools. A separate official SDK client exercised the public Streamable HTTP endpoint. The deployed local-ranking evaluation on 26 December returned 36/40, zero detected constraint violations, 3.50 calls per intent and 1,996.8 ms mean total elapsed time including network and verification reads. A live Sarvam audio round trip and constrained ranking were checked separately and consume provider credits. Timings vary with load and cold starts.
