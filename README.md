# Twiggy Genie — AI food ordering over MCP

A full-stack food-ordering demo built for the India AI Open Round 2 AI Engineer brief. It includes a responsive web UI, FastAPI commerce API, SQLite persistence, authenticated remote MCP tools, a deterministic Genie chat workflow, safety checks, and a repeatable 25-intent smoke evaluation.

## Features

- 120 restaurants and 3,000 dishes seeded from the supplied dataset.
- Sign-up, login, user profiles, dietary preferences, allergens, city and budget.
- Required `POST /api/eval/token` test-token contract.
- Restaurant discovery, menu, cart, order preview, order placement, tracking and cancellation.
- Eight MCP tools over Streamable HTTP at `/mcp`: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- Five-minute, one-time confirmation IDs bound to the user and exact cart contents.
- Server-side diet/allergen/closed-restaurant validation.
- Restaurant descriptions are treated as untrusted data; descriptions are omitted from MCP menu output.
- Order lifecycle simulator; statuses progress during tracking.

## Run locally

Requires Python 3.11+.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload
```

Open http://127.0.0.1:8000. Create an account or choose demo mode. API docs: http://127.0.0.1:8000/docs. Health: `/health` (includes `mcp_enabled`; it must be `true` on the deployed service).

Set a strong `APP_SECRET` in production. The default development secret must not be used in deployment. SQLite is used by default for a zero-configuration demo; mount persistent storage in production or migrate to managed PostgreSQL for multi-instance deployments.

## Required evaluation token

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \\
  -H 'Content-Type: application/json' \\
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Returns `{"token":"..."}`. Use it as `Authorization: Bearer <token>` for API requests and the MCP client.

## MCP connection

The MCP Streamable HTTP endpoint is `http://127.0.0.1:8000/mcp` (or your deployed base URL + `/mcp`). Confirm `/health` reports `mcp_enabled: true` before relying on it. Configure your MCP client with that URL and an HTTP `Authorization: Bearer <token>` header. Create a test token using the endpoint above. The tools are typed and use the authenticated user's profile for menu safety and user-owned carts/orders.

## Order safety flow

1. Add items. The API validates city, restaurant open status, diet and allergens.
2. Call `preview_order`. It creates a random confirmation ID valid for five minutes, bound to the user's current cart hash.
3. Show the cart and wait for explicit human approval.
4. Call `place_order` with that confirmation ID. The backend rejects missing, expired, reused, cross-user or stale-cart IDs.

The LLM/chat layer cannot bypass this backend contract. Orders above ₹2,000 are blocked for additional confirmation rather than silently placed.

## Evaluation

Run the server, then:

```bash
python evaluate.py http://127.0.0.1:8000
```

This executes the first 25 supplied intents against fresh test users and writes `eval-report.json`. It reports observed API response success, applicable deterministic assertions, allergen violations and latency. The report measures tool-trace length and observed latency. Paid-model cost is $0 because this deterministic starter agent does not call a paid LLM. This is a smoke evaluation, not proof of passing the organizer’s hidden tests. Do not claim unmeasured metrics as measured results.

## Publish to GitHub

Follow `GITHUB_SETUP.md` to create your public repository and push this project. The repository itself must be created after the brief unlock time.

## Deployment on Render

1. Push this folder to a new public GitHub repository.
2. In Render, choose **New → Blueprint** and select the repository; `render.yaml` configures the web service.
3. Ensure `APP_SECRET` is generated and configure persistent disk for `twiggy.db` if the plan supports it.
4. Wait for deployment, then test `/health`, `/docs`, `/api/eval/token` and `/mcp`.
5. Keep the service awake/available through the evaluation window. Free instances may sleep; choose a hosting plan that meets the brief's uptime requirement.

## Important limitations to disclose

- The current Genie is a deterministic intent-and-filter assistant, not an LLM-backed autonomous agent. This makes the demo reproducible and safe, but full semantic multi-turn support and the requested AI walkthrough quality require further work.
- ETA uses a city-centre coordinate approximation because the provided dataset has restaurant coordinates but the brief does not supply user-address geocoding. It is not a live maps ETA.
- SQLite is suitable for a single-instance demonstration, not horizontally scaled production.
- The over-₹2,000 path currently asks for additional confirmation but intentionally does not place such an order; implement a separate explicit high-value authorization flow if you choose to support it.

## Repository structure

```text
main.py                 FastAPI API + MCP server
static/index.html       Web application
static/style.css        Responsive styling
static/app.js           Browser application logic
data/                   Original supplied dataset
evaluate.py              25-intent smoke evaluator
ARCHITECTURE.md         System design and security decisions
```
## Demo Access

1. Open the [https://twiggy-genie-cf49.onrender.com/] (https://2200033104.github.io/twiggy-genie/).
2. Select **Try demo mode instead** on the login screen.
3. A temporary evaluation user and bearer token are generated automatically.
4. Explore restaurants, menus, cart, order preview and simulated ordering.

No shared demo email or password is required. Each demo session receives its own evaluation token.
