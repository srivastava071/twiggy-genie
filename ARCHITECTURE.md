# Twiggy Genie architecture

The browser sends chat text to FastAPI. The agent parses the request and uses FastMCP's in-process tool dispatcher. External MCP clients reach the same registered functions over authenticated Streamable HTTP. The commerce HTTP routes also use that dispatcher. There is one Python process and one SQLite database.

```mermaid
flowchart LR
    Browser[Web app: chat, voice, basket] -->|"/api/chat, bearer"| API[FastAPI]
    Client[External MCP client] -->|"/mcp Streamable HTTP, bearer"| API
    API --> Auth[Token check and user context]
    Auth --> Agent[agent.py: local rules, preview, yes]
    Agent -->|free-form requests| AI[ai_agent.py: search and basket only]
    AI <-->|tool calls| Sarvam[Sarvam chat model]
    Auth --> Tools[Eight MCP tools in commerce.py]
    Agent --> Tools
    AI --> Tools
    Tools --> Rules[Diet, allergy, budget, open and confirmation checks]
    Rules --> DB[(SQLite: users, sessions, groups)]
    Rules --> Menu[Read-only catalogue JSON]
```

Order confirmation:

```mermaid
sequenceDiagram
    participant U as User
    participant G as Genie or MCP client
    participant S as Server
    G->>S: preview_order
    S-->>G: total and confirmation_id, valid 5 minutes
    G->>U: Show items, price, ETA, address
    U->>G: yes
    G->>S: place_order(confirmation_id)
    alt total above ₹2,000
        S-->>G: ask again, new confirmation_id
        U->>G: yes
        G->>S: place_order(new confirmation_id)
    end
    S-->>G: order_id, PLACED
```

## Identity and data

The server stores scrypt password hashes with random salts. Sessions contain the SHA-256 digest of a random 32-byte bearer token, user ID and expiry. The middleware binds the bearer to the request context. Each transaction resolves its owner from the session. No tool accepts a user ID. The browser keeps the bearer in sessionStorage. Signing out revokes the server session and removes the browser copy. Issued tokens last 24 hours.

Each user has a JSON record containing profile, cart quantities keyed by dish ID, preview, chat state and order snapshots. A SQLite immediate transaction serializes writes, including simultaneous attempts to consume a confirmation. Transactions span individual tool calls. Concurrent chat turns on different devices can interleave. This storage layout favours a single-instance demo. At higher volume, separate sessions, orders and line items into indexed tables and use transactional row locks.

### Data model

| Store | Fields |
| --- | --- |
| `users` | id, unique email (empty for guests and eval users), password (salt and scrypt hash), state (JSON) |
| `sessions` | hash of the bearer token, user id, expiry |
| `users.state` | profile (city, diet, allergens, budget, address, coordinates), cart (dish id to quantity), preview (confirmation id, expiry), chat state, recent messages, orders by id |
| `parties` (open groups) | hash of the invite code, host user id, expiry, draft (restaurant, group budget, each member's portions) |
| Restaurant (JSON, read-only) | id, name, city, cuisine, rating, is_open, open_hours, price_band, coordinates |
| Dish (JSON, read-only) | id, restaurant_id, name, price, veg_type, jain_friendly, spice_level, allergens, rating, prep_minutes |

Each order keeps the dish ids, quantities, delivery profile and creation time. Prices come from the catalogue, so a menu price change would alter old totals. A production version should store the price paid.

## Trade-offs

| Choice | Gain | Cost |
| --- | --- | --- |
| One JSON state per user in SQLite | Simple, and each change is atomic | No order queries across users, one server only |
| Catalogue in memory | Fast search, no database setup | Menu changes need a restart |
| Limits and confirmation in code, not in the prompt | The model cannot skip them | More code, and some requests are refused strictly |
| Model gets two tools only | It cannot place or cancel an order | Code must handle yes, no, tracking and cancelling |
| Local rules as a fallback | Works with no key or when the provider fails | Two paths to test, and rules know fewer phrases |
| Descriptions never loaded | Injected menu text cannot reach the model | Helpful description text is lost |
| Order stages computed from elapsed time | No background worker | A simulation, not real kitchen updates |

Next steps would be a hosted database, a separate held-out evaluation set and real delivery updates.

## Safety boundaries

- The catalogue loader discards every restaurant description. Remaining catalogue fields are used as data. The UI renders text with textContent.
- A match must pass both saved and requested restrictions. Saved diet and allergy checks run again at mutation and placement. Jain means vegetarian and Jain-friendly. Eggetarian permits veg and egg. The saved budget caps the entire basket, except that a group basket uses the budget its host set. One order uses one restaurant.
- A random preview ID lives in the user's transaction state for five minutes. New previews supersede old ones. Cart or profile changes invalidate it. Chat accepts an affirmative response only for a preview it presented. A total above ₹2,000 rotates the ID after the first yes. The next yes consumes that ID and creates one order. The protocol cannot prove an external client actually showed the user a prompt. External clients must obtain consent.
- The simulator uses elapsed wall time in 30-second stages. Cancellation is available during PLACED and ACCEPTED. The browser consumes a change-only SSE feed checked every two seconds. Reopening the app reconstructs status from creation time.
- Travel minutes equal the ceiling of two times estimated kilometres using a local equirectangular approximation. ETA adds preparation minutes. The longest item sets the basket ETA. Coordinates default to the selected city centre. Free-text addresses are labels, with no geocoding.

## Agent decisions

A local parser extracts known dish phrases, cuisines, quantity, price, time, dietary terms and spice. It asks a single question for vague requests or edits without a target. It ranks eligible matches by rating, ETA and price, with a Healthy preference for light meals. If a request cannot be fulfilled, it can suggest an alternative without adding it. The most frequent or latest personal order can be repeated through fresh checks. Requests for cheap or premium food rank by price band. Voice input is sent as a chat message when the speaker pauses.

Example failure from evaluation: two chicken biryanis in Delhi had no open matching restaurant. The first version asked the user to pick another dish. The revised version searches again with the same dietary, price and ETA filters and can name an alternative. An alternative still counts as a miss for that exact order.

## Optional AI boundary

With the AI agent on, `ai_agent.py` runs a loop of up to five calls to sarvam-105b-conversations. The model has two tools: search and update_basket. Both go through the same MCP functions that outside clients use. Yes, no, tracking, cancellation, exact dish IDs, ideas and simple quantity changes stay in code and never reach the model.

- **Why it cannot order.** The model has no preview, place or cancel tool. After a basket change, code creates the preview and stores its confirmation ID. Only the user's next yes can use it.
- **Limits.** Code reads price, time, diet and allergen limits from the message and applies them to every search. It checks them again after a basket change. One failed change undoes all changes from that request. The model may only add IDs that a search returned.
- **Ask or act.** If a search finds what the user described, code tells the model to act, since the preview still needs a yes. If a dish, cuisine or restaurant the user named is missing, code blocks additions, so the model can only offer an alternative. With no clue at all, the prompt asks for one short question.
- **Wrong ingredient.** In one evaluation run, “chicken biryani for two” got mutton biryani. Code now rejects an added dish that lacks the main ingredient the user named.
- **Large orders.** If 10 or more portions do not fit the limits, code asks about ₹2,000 and fewer portions. Any preview above ₹2,000 needs a second yes.
- **Untrue replies.** Code challenges replies that claim a change that did not happen or offer a dish no search returned. After two challenges it uses a fixed reply.
- **Failure.** Provider errors, call limits and unfinished loops fall back to the local parser.
- **Data sent.** Recent messages, the basket, the time in India, matching dishes and, when an item is over budget, the spending limit. Profile records, addresses, tokens, restaurant descriptions and confirmation IDs are not sent. Users can still type personal data into a message.

Example of a failure and its fix: on “jain food, gluten free” the first version described dishes and asked whether to add one, even though the request was clear. Moving the ask-or-act decision into code fixed this group of misses.

The microphone records a short browser clip. The page stops recording when the speaker pauses. The server checks media type and size, then Saaras v4 transcribes it in Roman script. Translation was dropped because it changed meaning: “haan, order kar do” came back as a question. The transcript is sent as a chat message, and Bulbul v3 returns a base64 WAV of the reply. Typed messages are read aloud only when enabled. The application does not persist audio. Provider usage and retention policies still apply. These integrations are optional and consume the operator's API allowance.
