# Claude Code Instructions

## Commit Guidelines
- Never add "Co-Authored-By" lines to commit messages

## Architecture: Multi-Game Platform

One FastAPI app and one Vite build serve several games under a shared base URL
(`/murder-mystery`, `/basta`, ...) plus single-user tools (`/embroidery`).
To add a game, follow `docs/adding-a-game.md`.

### Backend (`backend/app/`)
- `main.py` lists every game (`GAMES`) and tool (`TOOLS`) and mounts them.
- `shared/` is the platform: `GameStore` and `BaseGameRoom` (`game_state.py`), the
  lobby and WebSocket router factories (`routes/`), `GameRegistration` (`registry.py`),
  narration and timing helpers (`narration.py`), `base_game_info` (`info.py`).
- Each game is one package: `config.py`, `models.py`, `game_state.py`, `info.py`,
  `routes.py`, a rules module, and `__init__.py` exporting `GAME`.

### Frontend (`frontend/src/`)
- `shared/` holds `createGameApi`, `useWebSocket`, `useSessionRestore`, session
  storage helpers, `mountApp`, and shared components. Import it as `@shared/...`.
- Each game is one folder named after its slug, with its own `main.tsx` entry point,
  plus `frontend/<slug>.html` and an entry in `GAMES` in `frontend/vite.config.ts`.

### Conventions
- Keep game rules out of `routes.py`: routes validate, mutate the room, and broadcast.
- In routes, use `store.require_room / require_host / require_player` rather than
  hand-written lookups, and `shared.narration.wait_event` for "wait or time out".
- Put something in `shared/` only when a second game needs it.

### Checks
- Backend: `cd backend && uv run pytest tests/ -q` (about three minutes) and
  `uvx ruff check app --select F`.
- Frontend: `cd frontend && npm run build` (typecheck + build; there are no frontend tests).
