# Twiggy Genie

A simulated food ordering app for six cities. Includes 120 restaurants, 3,000 dishes and 40 supplied test requests. No paid services or model keys required.

## Run on Windows

Extract the ZIP and double-click Start.cmd. First launch requires Python 3.13 and internet access to install dependencies. Keep the terminal open and visit http://127.0.0.1:8123. Press Ctrl+C to stop.

Or run from the source directory in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn main:app --port 8123
```

Guests start in Bengaluru with a vegetarian profile, ₹500 budget and no recorded allergies. Click the city to edit your profile. Saving clears the basket. Use Sign in to create a persistent account or return to one.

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

Prices are INR. Search also supports query, cuisine, city, diet, exclude_allergens, min_spice and max_spice. Set mode to set with quantity zero to remove an item. For a swap use mode replace and replace_id. The seed is_open flag governs availability. Supported allergy labels are peanut, tree_nut, soy, gluten, egg, shellfish and dairy. Only catalogue labels are checked. This simulator cannot assess real-world ingredients or cross-contact.

## Reproduce the checks

Run each command separately with the virtual environment Python.

```powershell
.\.venv\Scripts\python test_mcp.py
.\.venv\Scripts\python test_chat.py
.\.venv\Scripts\python evaluate.py
```

The first test uses the official MCP client over a real loopback connection. The second tests account and conversation flows. Both passed locally. The evaluator uses a temporary database, fresh users, FastAPI TestClient, the chat endpoint and the registered tool dispatcher.

| Local evaluation | Result |
| --- | ---: |
| Task successes | 36/40 (90%) |
| Detected constraint violations | 0 |
| Mean agent tool calls | 3.50 |
| Mean elapsed time per case | 35.1 ms |
| Model API cost | $0 |

Timing includes verification reads and follow-up yes where applicable. It excludes account setup, browser rendering, network round trips and artificial text pacing. Tool counts exclude evaluator probes. These are local measurements, not hidden-test results. The 40 cases include repeated phrasing. Checks cover initial basket limits, saved diet, listed allergens, city, open status, premature placement and selected outcome checks. They do not measure unrestricted language understanding.

Cases 15 and 29 missed chicken biryani for two in Delhi and Pune. Cases 20 and 34 missed eligible desserts in Mumbai and Hyderabad. There were no matching open options. Cases 5 and 6 use safe fallback checks because the ₹400 profile blocks the large basket and Spice House 7 is absent. Separate tests exercise genuine high-value placement and description stripping.

## Deployment

Use the Dockerfile on a single-instance Python container host. Set PUBLIC_HOST to the exact public hostname without scheme or port. Mount a writable persistent volume at /store for the twiggy user. Forward the original Host and HTTPS scheme through a trusted proxy, allow streaming, disable response buffering and expose /mcp without rewriting the path. Configure trusted proxy IPs via FORWARDED_ALLOW_IPS. Use HTTPS publicly. Verify token issuance and MCP initialization against the deployed URL. Rate-limit public signup and eval routes at the gateway and use synthetic demo profiles.

The agent is rule-based. Unfamiliar paraphrases, compound substitutions and unrecognized restrictions can be missed. Persist important restrictions in the profile. No group links, live routing, real payments or vendor dispatch. See ARCHITECTURE.md for privacy, concurrency and confirmation boundaries. The supplied data is included for challenge use. Check redistribution terms before publishing.
