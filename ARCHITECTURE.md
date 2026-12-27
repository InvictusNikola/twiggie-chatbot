# Architecture

```mermaid
flowchart LR
    B[Chat page] -->|POST /api/chat, events stream back| G[Genie agent loop]
    G -->|chat completions| L[LLM, Gemini by default]
    G -->|MCP over HTTP, user's token| M[MCP server /mcp]
    C[Claude, Cursor, Inspector] -->|MCP over HTTP, user's token| M
    B -->|REST /api| R[Commerce API]
    M --> S[shop.py: rules, cart, orders]
    R --> S
    S --> D[(SQLite or Postgres)]
```

It is one FastAPI app. Genie calls the MCP server over HTTP like an outside client would, so it has no shortcut around the rules.

## Files

| File | Job |
|---|---|
| `app/rules.py` | Diet, allergy and distance rules, no database |
| `app/shop.py` | Search, cart, preview, orders, simulator |
| `app/mcp_server.py` | The 8 MCP tools, thin wrappers around `shop.py` |
| `app/api.py` | REST API and the chat endpoint |
| `app/agent.py` | Genie's loop, prompt and the "did the user say yes" check |
| `app/auth.py` | Passwords and tokens |
| `evals/run_evals.py` | End to end checks with the sample intents |

## Data model

```mermaid
erDiagram
    RESTAURANT ||--o{ DISH : sells
    USER ||--o{ TOKEN : has
    USER ||--o{ CART_ITEM : has
    DISH ||--o{ CART_ITEM : "is in"
    USER ||--o{ CONFIRMATION : previews
    USER ||--o{ ORDER : places
    ORDER ||--|{ ORDER_ITEM : contains
    USER ||--o| CHAT : has
```

Every cart, confirmation, order and chat row has a `user_id`, and every query filters by the user behind the token.

## Safety: the model suggests, the code decides

- **Allergies and diet.** `why_blocked()` runs in search, when adding to the cart, at preview and again when ordering.
- **Confirmation id.** `preview_order` stores what the user saw: items, prices, total and address. `place_order` needs that id and checks that it belongs to this user, is under 10 minutes old, is unused, and still matches the cart. A model can be tricked into saying "the user agreed", but it can't invent a valid id.
- **A real yes.** An id alone doesn't prove the user saw the preview, so Genie also checks in code that the preview came in an earlier message and that the latest message is a yes.
- **Above ₹2,000.** The first `place_order` call always fails and asks again.
- **Injected text.** Restaurant descriptions never reach the model. Even if a trick got through, the address comes only from the profile and ordering still needs the checks above.

## Ask or act

Genie asks one question when the message has no dish, cuisine, taste, meal or price, or refers to something that isn't there. The current cart is added to every prompt, so "make it two" with an empty cart is clearly unclear. Otherwise it picks a good match, because the preview gives the user a chance to correct it.

## Trade-offs

- **Status from the clock.** Order status is worked out from the time passed, not by a background job. It survives restarts, but it can't push updates.
- **No geocoding.** ETA uses the city centre as the user's location: slowest dish + straight-line distance at 25 km/h.
- **`is_open` decides, not `open_hours`.** The brief says `is_open: false` must not take orders. Hours are only shown.
- **No delivery fee**, so "under ₹300" means the total the user sees.
- **One restaurant per cart**, like real delivery apps.
- **External MCP clients.** The server can't see whether the person using Claude or Cursor really said yes. It can only enforce the preview, the id and the second ask.
- **Allergies said only in chat** are kept for that chat by a word check, so an unusual phrasing can be missed. Allergies in the profile are always enforced.
- **SQLite by default.** On Render's free plan, accounts reset when the server restarts. Setting `DATABASE_URL` to a Postgres database fixes that.
- **No rate limits yet** on login, chat or test tokens.
