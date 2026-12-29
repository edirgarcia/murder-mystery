# Nyxx Party Games

A browser-based multiplayer party game platform. One FastAPI backend serves room management, game APIs, WebSockets, and production static files for several React/Vite games.

Players join from their phones with a 4-letter room code or QR link. Hosts run the shared lobby flow, start the game, and use a dashboard view where the game needs one.

## Games

| Game | Local Path | API Prefix | Summary |
|---|---|---|---|
| Murder Mystery | `/murder-mystery/` | `/api/mm/games` | Logic-puzzle deduction game where players share clue cards and identify the murderer and weapon. |
| Funny Questions | `/funny-questions/` | `/api/fq/games` | "Most likely to" voting game with configurable spice levels, scoring, and shame mechanics. |
| Werewolf | `/werewolf/` | `/api/ww/games` | Social deduction game with hidden roles, night actions, day votes, and live narration. |
| Prisoner's Dilemma | `/prisoners-dilemma/` | `/api/pd/games` | Team trust/betrayal strategy game with hidden spies and round-by-round accusations. |
| Trading City | `/trading-city/` | `/api/tc/games` | Economic strategy: specialised cities, hidden surplus lots, open ascending auctions, projects and a player-shaped global market. |
| Basta | `/basta/` | `/api/ba/games` | Word race: one answer per category for the round's letter, with peer vetoes. |
| Vote | `/vote/` | `/api/vt/games` | Host-driven rating of a series of items (used for the sake tasting). Hidden from the main menu. |
| Mario Kart Awards | `/awards/` | `/api/aw/games` | Anonymous award voting: players pick their number (1-15), vote for someone else in each category, host reveals winners. Hidden from the main menu. |

Stitch Studio (`/embroidery/`, `/api/em`) is a single-user embroidery tool served by the same app; it has no lobby.

## Quick Start

Prerequisites:

- Python 3.12+
- Node.js 20+
- [uv](https://docs.astral.sh/uv/)
- npm

Install dependencies:

```bash
cd backend
uv sync --dev

cd ../frontend
npm install
```

Run the backend and frontend together:

```bash
cd ..
./run.sh
```

Local URLs:

- Main menu: `http://localhost:5173/`
- Each game: `http://localhost:5173/<slug>/` (for example `/murder-mystery/`, `/basta/`)
- Backend API docs: `http://localhost:8000/docs`

## Running Services Manually

Backend:

```bash
cd backend
uv run uvicorn app.main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm run dev
```

## Developer Tools

`backend/tools/` holds balance and manual-check scripts that are **not product
code**: a Trading City economy simulator, and work-in-progress headless-Chrome
scripts (these require Google Chrome installed locally). See
[`backend/tools/README.md`](backend/tools/README.md).

## Tests And Checks

Backend tests:

```bash
cd backend
uv run pytest tests/ -v
```

Frontend production build:

```bash
cd frontend
npm run build
```

## Architecture

The backend is a single FastAPI app:

- Shared lobby routes create rooms, join players, return game info, and manage common WebSocket connections.
- Each game is one package that owns its state model, routes, rules and game loop, and exports a single `GAME` registration that `main.py` mounts.
- State is in memory. There is no database, so rooms are ephemeral and do not survive process restarts.
- In production, FastAPI also serves the Vite build output and handles SPA fallbacks for each game path.

The frontend is a multi-entry Vite app:

- `frontend/index.html` is the main menu.
- Each game has its own HTML entry point and React app under `frontend/src/<game>/`.
- Shared frontend helpers live under `frontend/src/shared/`.
- Vite proxies game-prefixed API/WebSocket paths to the backend during development.

## Project Structure

```text
backend/
  app/
    main.py                # FastAPI app: the GAMES/TOOLS lists, static serving
    shared/                # Lobby + WebSocket routers, room store and guards,
                           #   narration/timing helpers, game registry
    <game>/                # One package per game:
      config.py            #   slug, API prefix, player limits, timers
      game_state.py        #   room dataclass + store
      info.py              #   lobby info response
      routes.py            #   endpoints and the async game loop
      scoring.py | game_logic.py | engine.py   # rules, kept out of routes
    murder_mystery/puzzle/ # Logic puzzle generation engine
    embroidery/            # Stitch Studio (a tool, not a game)
  scripts/                 # Puzzle pre-generation
  tools/                   # Trading City simulator and browser scripts
  tests/

frontend/
  index.html               # Main menu (hand-written links)
  <slug>.html              # One HTML shell per game
  vite.config.ts           # GAMES slug list: build inputs, dev proxy, SPA fallback
  src/
    shared/                # API client, WebSocket + session hooks, components, types
    <slug>/                # One folder per game: main.tsx, App.tsx, api/, context/,
                           #   pages/, components/, types/, theme.css

docs/
  adding-a-game.md         # Checklist for adding a game
  architecture.md          # Murder Mystery puzzle engine notes
  audio.md                 # Audio/narration notes
  deployment.md            # Azure Container Apps deployment runbook
```

To add a game, follow [docs/adding-a-game.md](docs/adding-a-game.md).

## Deployment

Production runs as a single Docker container on Azure Container Apps. The container builds the frontend, installs the backend, and serves both from FastAPI.

The site is served at `https://www.nyxxgames.com/`, with each game under `/<slug>/`.

See [docs/deployment.md](docs/deployment.md) for the full build, push, and Azure Container Apps update flow.

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI, Pydantic, WebSockets, OR-Tools CP-SAT |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS |
| Package management | uv, npm |
| Runtime state | In-memory rooms |
| Production | Docker, Azure Container Apps, Azure Container Registry |

