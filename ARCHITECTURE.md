# Twiggy Genie architecture

The browser sends chat text to FastAPI. The agent parses the request and uses FastMCP's in-process tool dispatcher. External MCP clients reach the same registered functions over authenticated Streamable HTTP. The commerce HTTP routes also use that dispatcher. There is one Python process and one SQLite database.

## Identity and data

The server stores scrypt password hashes with random salts. Sessions contain the SHA-256 digest of a random 32-byte bearer token, user ID and expiry. The middleware binds the bearer to the request context. Each transaction resolves its owner from the session. No tool accepts a user ID. The browser keeps the bearer in sessionStorage. Signing out revokes the server session and removes the browser copy. Issued tokens last 24 hours.

Each user has a JSON record containing profile, cart quantities keyed by dish ID, preview, chat state and order snapshots. A SQLite immediate transaction serializes writes, including simultaneous attempts to consume a confirmation. Transactions span individual tool calls. Concurrent chat turns on different devices can interleave. This storage layout favours a single-instance demo. At higher volume, separate sessions, orders and line items into indexed tables and use transactional row locks.

## Safety boundaries

- The catalogue loader discards every restaurant description. Remaining catalogue fields are used as data. The UI renders text with textContent.
- A match must pass both saved and requested restrictions. Saved diet and allergy checks run again at mutation and placement. Jain means vegetarian and Jain-friendly. Eggetarian permits veg and egg. The saved budget caps the entire basket, except that a group basket uses the budget its host set. One order uses one restaurant.
- A random preview ID lives in the user's transaction state for five minutes. New previews supersede old ones. Cart or profile changes invalidate it. Chat accepts an affirmative response only for a preview it presented. A total above ₹2,000 rotates the ID after the first yes. The next yes consumes that ID and creates one order. The protocol cannot prove an external client actually showed the user a prompt. External clients must obtain consent.
- The simulator uses elapsed wall time in 30-second stages. Cancellation is available during PLACED and ACCEPTED. The browser consumes a change-only SSE feed checked every two seconds. Reopening the app reconstructs status from creation time.
- Travel minutes equal the ceiling of two times estimated kilometres using a local equirectangular approximation. ETA adds preparation minutes. The longest item sets the basket ETA. Coordinates default to the selected city centre. Free-text addresses are labels, with no geocoding.

## Agent decisions

A local parser extracts known dish phrases, cuisines, quantity, price, time, dietary terms and spice. It asks a single question for vague requests or edits without a target. It ranks eligible matches by rating, ETA and price, with a Healthy preference for light meals. If a request cannot be fulfilled, it can suggest an alternative without adding it. The most frequent or latest personal order can be repeated through fresh checks. Requests for cheap or premium food rank by price band. Voice input fills the composer for review.

Example failure from evaluation: two chicken biryanis in Delhi had no open matching restaurant. The first version asked the user to pick another dish. The revised version searches again with the same dietary, price and ETA filters and can name an alternative. An alternative still counts as a miss for that exact order.

## Optional AI boundary

With AI picks enabled, the server sends the user's message and a shortlist of up to 12 filtered dishes to sarvam-105b-conversations. No bearer tokens, profile records, restaurant descriptions or confirmation IDs are part of this payload. Users can still type personal data into a message. The returned ID must belong to the shortlist. Malformed responses stop the operation. A user can switch to local ranking. The model has no interface to call place_order.

The microphone records a short browser clip. The server checks media type and size before asking Saaras v4 to translate it. Transcripts populate the composer for review. Bulbul v3 returns a base64 WAV to play when enabled. The application does not persist audio. Provider usage and retention policies still apply. These integrations are optional and consume the operator's API allowance.
