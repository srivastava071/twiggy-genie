# How Twiggy Genie works

This page explains how I put the app together, why I made each choice and what I would change next.

The main idea is simple: **the AI can suggest, but only code can decide.** Diet, allergy, budget and order confirmation are all checked in code, so a wrong or tricked model cannot get past them.

## The big picture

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

Everything runs in one Python process with one SQLite database. The web chat and outside MCP clients use the same eight tools, so the same rules apply to both.

| File | Job |
| --- | --- |
| `main.py` | Web server, sign-in, chat stream, order tracking stream |
| `commerce.py` | Data, the eight MCP tools and all ordering rules |
| `agent.py` | Local chat rules, preview, yes and no |
| `ai_agent.py` | Sarvam agent loop and its checks |
| `language.py` | Hindi and Hinglish phrases, spoken numbers |
| `sarvam.py` | Calls to Sarvam for chat and voice, with limits |
| `groups.py`, `group.js` | Group orders |
| `evaluate.py` | The 40-request evaluation |

## Data model

| Store | Fields |
| --- | --- |
| `users` | id, unique email (empty for guests and eval users), password (salt and scrypt hash), state (JSON) |
| `sessions` | hash of the bearer token, user id, expiry |
| `users.state` | profile (city, diet, allergens, budget, address, coordinates), cart (dish id to quantity), preview (confirmation id, expiry), chat state, recent messages, orders by id |
| `parties` (open groups) | hash of the invite code, host user id, expiry, draft (restaurant, group budget, each member's portions) |
| Restaurant (JSON, read-only) | id, name, city, cuisine, rating, is_open, open_hours, price_band, coordinates |
| Dish (JSON, read-only) | id, restaurant_id, name, price, veg_type, jain_friendly, spice_level, allergens, rating, prep_minutes |

Each order keeps the dish ids, quantities, delivery profile and creation time. Prices come from the catalogue, so a menu price change would alter old totals. A real product should store the price paid.

## Sign-in and user isolation

I never store a password or token in plain text. Passwords use scrypt with a random salt. A token is 32 random bytes, only its hash is saved, and it lasts 24 hours.

No tool accepts a user id. The server finds the user from the token, so one user cannot reach another user's basket or orders. Signing out deletes the session on the server.

## Placing an order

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

I keep the confirmation ID in code and not in the prompt, because a model can be talked into skipping a step. Without a valid ID, `place_order` fails.

- The ID is random and lasts five minutes.
- A new preview, a basket change or a profile change cancels the old ID.
- Above ₹2,000, the first yes gives a new ID and the order needs a second yes.
- Each ID works once. Database writes run one at a time, so two quick clicks cannot place two orders.

One limit: for an outside MCP client, my server cannot prove that the client really asked the user.

## Rules checked in code

- **Diet and allergies:** checked in search, again when adding a dish and again when placing the order. Jain means vegetarian and marked Jain-friendly.
- **Budget:** covers the whole basket. A group order uses the budget its host sets.
- **Restaurants:** closed restaurants cannot take orders, and one order uses one restaurant.
- **Injected text:** some restaurant descriptions in the dataset contain instructions for the AI. I never load descriptions, so that text cannot reach the model or the page.
- **ETA:** preparation time plus travel time. Travel is two minutes per estimated kilometre, rounded up. The slowest dish sets the basket ETA.
- **Order stages:** PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED, 30 seconds each. You can cancel in the first two.

## How the agent works

There are two ways to answer a message.

**Local rules** (`agent.py`) pick out the dish, cuisine, price, time, diet and spice from the text. Matches are ranked by rating, ETA and price. This is free and fast, but it only knows common phrases.

**The AI agent** (`ai_agent.py`) uses the sarvam-105b-conversations model in a loop of up to five calls. The model gets only two tools: search and update basket. It cannot preview, place or cancel an order. Yes, no, tracking, cancelling and simple edits always stay in code.

### When it asks and when it acts

- If a search finds what the user described, it adds the best match. This is safe because the preview still needs a yes.
- If the user named a dish, cuisine or restaurant that is not available, code blocks adding anything. The agent can only offer an alternative.
- If there is no clue at all, like “I'm hungry”, it asks one short question.

### Checks on the model

- It can only add dish IDs that a search returned.
- Price, time, diet and allergy limits in the message are read by code and applied to every search and basket change.
- If one change in a request fails, all changes in that request are undone.
- If it says it added something but did not, code challenges it. After two tries, code sends a fixed reply.
- If Sarvam fails or a limit is reached, the local rules answer.

### What Sarvam receives

Recent messages, the basket, the time in India, matching dishes and, when an item is over budget, the spending limit. I do not send the saved profile, address, token, restaurant descriptions or confirmation ID. A user can still type personal details into a message.

## Voice

The page records until you pause. Sarvam's Saaras model turns the audio into text, with the menu's dish names as hints. The text goes to the chat like a typed message, and the Bulbul model reads the answer aloud. The app does not save audio.

At first I translated speech into English. That changed the meaning: “haan, order kar do” came back as a question. Now the speaker's own words are kept.

## Failures and fixes

| What went wrong | What changed |
| --- | --- |
| “Jain food, gluten free” got a list and a question, even though the request was clear | The ask-or-act decision moved from the prompt into code |
| “Chicken biryani for two” once got mutton biryani | Code rejects a dish without the main ingredient the user named |
| Two chicken biryanis in Delhi: no open restaurant has it | The agent offers an alternative with the same limits. This still counts as a miss |
| The delivery address was in the chat history sent to Sarvam | It is removed before sending, and a test checks for it |

## Trade-offs

| Choice | Why I like it | What it costs |
| --- | --- | --- |
| One JSON state per user in SQLite | Simple, and each change fully saves or not at all | No order search across users, one server only |
| Menu kept in memory | Fast search, no database setup | Menu changes need a restart |
| Limits and confirmation in code | The model cannot skip them | More code, and some requests are refused strictly |
| Only two tools for the model | It cannot place or cancel an order | Code must handle yes, no, tracking and cancelling |
| Local rules as a backup | Works without a key or when Sarvam is down | Two paths to test |
| Descriptions never loaded | Injected text has no way in | Useful description text is lost |
| Order stages based on time | No background worker | It is a simulation |

## What I would do next

1. Move to a hosted database with separate tables for orders and items, and store the price paid.
2. Test the agent on new requests that were not used to improve it.
3. Add weather-based suggestions and real delivery updates.
