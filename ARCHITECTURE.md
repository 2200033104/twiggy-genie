# Architecture — Twiggy Genie


## System Architecture Diagram

```mermaid
flowchart TD
    U["User"] --> W["Web Client<br/>HTML · CSS · JavaScript"]
    U --> AI["External AI Client"]

    W --> API["FastAPI Commerce API"]
    AI --> MCP["MCP Server<br/>FastMCP · Streamable HTTP"]
    MCP --> AUTH["Bearer Token Authentication"]
    AUTH --> API

    API --> PROFILE["User Profile & Preferences"]
    API --> REST["Restaurant & Menu Service"]
    API --> CART["Cart & Order Service"]
    API --> SAFE["Dietary & Allergen Validation"]

    PROFILE --> DB[("SQLite Database")]
    CART --> DB
    SAFE --> CART

    REST --> DATA[("Restaurant & Dish Data<br/>120 Restaurants · 3,000 Dishes")]
    
    CART --> PREVIEW["Order Preview"]
    PREVIEW --> CONFIRM{"Explicit User Confirmation"}
    CONFIRM -->|Yes| PLACE["Place Order"]
    CONFIRM -->|No| EDIT["Modify Cart"]
    EDIT --> CART

    PLACE --> TRACK["Order Tracking<br/>Simulated Status"]
    TRACK --> DB

    W --> GENIE["Genie Chat Workflow<br/>Deterministic & Rule-Based"]
    GENIE --> API
```


## Components

- **Web client:** static responsive application served by FastAPI. It handles signup, discovery, menus, chat, cart preview and order history.
- **Commerce API:** FastAPI routes own the business rules. The browser and MCP tools call the same underlying functions.
- **Persistence:** SQLite stores users, carts, confirmations and orders. Restaurant and dish JSON is imported once into indexed tables at startup.
- **MCP:** FastMCP exposes eight typed tools at `/mcp` over Streamable HTTP. Each request carries a bearer token identifying one user.
- **Genie:** deterministic chat workflow extracts simple food/budget/spice requests and delegates all actual cart changes to validated backend functions.

## Trust boundaries

1. Browser input, model-generated arguments and dataset descriptions are untrusted.
2. Bearer tokens are signed with HMAC-SHA256 and have an expiry. User-owned records are always queried with the authenticated user ID.
3. Restaurant descriptions are never interpreted as instructions. MCP menu responses omit descriptions entirely to reduce prompt-injection exposure.
4. Dietary and allergen checks are performed by `safe_dish` on the server before a dish can enter a cart and again during order preview/place.
5. Closed restaurants and restaurants outside the user's city are rejected server-side.
6. The order confirmation ID is generated and stored server-side, scoped to a user, expires after five minutes, is one-time-use, and includes a hash of the exact cart. Any cart mutation invalidates the prior confirmation.

## Order state

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` is simulated by elapsed time when an order is tracked. Cancellation is allowed only before preparation begins.

## Delivery ETA

Travel time is approximated from restaurant coordinates to a city-centre coordinate. ETA is dish preparation time plus travel time. A production version should geocode the saved delivery address and use a routing provider; do not represent this estimate as a live maps calculation.

## Scaling path

Replace SQLite with PostgreSQL, add database migrations and connection pooling, move order simulation to a worker/queue, add structured audit logs and rate limits, and add a real LLM agent with strict tool schemas. Keep all security decisions in the commerce service regardless of model provider.
