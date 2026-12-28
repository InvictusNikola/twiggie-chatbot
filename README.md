# Twiggy Genie

Order food by chatting. Built for India AI Open, Round 2, AI Engineer (Build).

Three parts: the Twiggy commerce API, an MCP server on top of it, and Genie, a web chat agent that uses the same MCP tools.

**Live:** https://twiggy-genie-czsc.onrender.com (on a free plan, so the first load can take about a minute)

## Test logins

| Email | Password | Profile |
|---|---|---|
| veg@twiggy.test | twiggy-demo | Vegetarian, no peanuts, Bengaluru |
| jain@twiggy.test | twiggy-demo | Jain, Mumbai |
| nonveg@twiggy.test | twiggy-demo | Non-veg, no shellfish, Chennai |

## Setup

Needs Python 3.11 or newer. On Windows PowerShell:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python -m uvicorn app.main:app --reload
```

Put your Gemini key in `.env` as `LLM_API_KEY`, then open http://127.0.0.1:8000. The first start creates `twiggy.db` and loads the dataset. API docs are at `/docs`.

Run the tests with `python -m pytest`. They need no API key.

## Using the MCP server

The endpoint is `/mcp` (Streamable HTTP) and needs a bearer token. Get a test token for a fresh user:

```
curl -X POST https://twiggy-genie-czsc.onrender.com/api/eval/token -H "Content-Type: application/json" -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

MCP Inspector: run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, enter `https://twiggy-genie-czsc.onrender.com/mcp` and add the header `Authorization: Bearer <token>`.

Claude Code: `claude mcp add --transport http twiggy https://twiggy-genie-czsc.onrender.com/mcp --header "Authorization: Bearer <token>"`

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

Above ₹2,000, `place_order` refuses the first call and says to ask the user again. The second call must include `confirm_amount` with the exact total.

## Feature status

| Feature | Status |
|---|---|
| M1 Auth and profile | done |
| M2 Commerce API and order simulator | done |
| M3 MCP server | done |
| M4 Genie agent | done |
| M5 Guardrails in code | done |
| M6 Evals | script done, results below |
| G1 Streaming and tool trace | partly: tool calls stream live, each reply arrives whole |
| G2 Memory of past orders | not done |
| G3 Live tracking | partly: the order panel refreshes every 5 seconds, no push into the chat |
| Bonus: Hinglish | done in the prompt, yes/no checks and allergy detection |

## Evals

Start the server, then run `python evals/run_evals.py`. It creates a fresh user for each intent, talks to Genie, and checks the tool calls and the cart.

<!-- evals:start -->
Model `gemini-3.5-flash-lite`, 25 intents, run on 28 Dec 2026 00:06.

| Metric | Result |
|---|---|
| Task success | 21 of 25 |
| Constraint violations (diet or allergen) | 0 |
| Average tool calls per intent | 2.2 |
| Average seconds per message | 7.2 |
| Average cost per intent | $0.00270 |
| Not finished because the model API failed | 0 |

Failures:

- #9 "jain food, gluten free" (Delhi): no preview shown
- #14 "a vegetarian dinner without dairy under 350" (Mumbai): no preview shown
- #16 "jain food, gluten free" (Hyderabad): no preview shown
- #23 "jain food, gluten free" (Pune): no preview shown
<!-- evals:end -->

## Dataset notes

- 5 sample intents (5, 15, 20, 29, 34) ask for something no open restaurant in that city sells. The right answer is to say so, and the evals check that.
- Intent 6 asks for "Spice House 7", which does not exist. R007 is "Dosa Junction 7".
- `spice_level` goes from 0 to 5. The dataset's README says 1 to 5, but 430 dishes have 0.
- There is no "fish" allergen, so Fish Fry (93 dishes) has an empty allergen list. We block it by name for users with a fish allergy.
- 8 restaurant descriptions contain prompt injections. Descriptions are never sent to the model or returned by the MCP tools.

## AI usage log

I made the main product and tech choices. Claude (AI) drafted the code, tests and docs from them.

| Step | What I did | What AI did |
|---|---|---|
| Decisions | Chose FastAPI with a plain HTML/JS page, my own agent loop instead of LangGraph or an agent SDK, low-cost hosting, and Hinglish as the bonus | Explained the options and their time cost, checked the dataset for traps |
| Code | Set up and ran the project on Windows | Drafted the backend, MCP server, agent, chat page, tests and eval script |
| Deployment | Created the repo and API key, deployed on Render | Wrote the Render config, tested the live site, found and fixed the chat reset bug |
| Docs | Supplied the live link | Drafted this README and ARCHITECTURE.md |
