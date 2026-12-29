# Adding a game

A game is one backend package, one frontend folder, and one HTML shell, all named
after its slug (`my-game` in URLs and frontend paths, `my_game` in Python).
The smallest complete examples to copy are `vote` and `awards`.

## Backend: `backend/app/my_game/`

| File | Holds |
|---|---|
| `config.py` | `SLUG`, `API_PREFIX` (`/api/<xx>/games`), `MIN_PLAYERS`, `MAX_PLAYERS`, timers |
| `models.py` | Pydantic request bodies |
| `game_state.py` | `MyRoom(BaseGameRoom)` dataclass and `store = GameStore(MyRoom)` |
| `info.py` | `build_game_info(room)`: spread `base_game_info(...)`, add your fields |
| `routes.py` | `router = APIRouter(prefix=API_PREFIX)` and the game's endpoints |
| rules module | Pure game rules, kept out of `routes.py` (`scoring.py`, `game_logic.py`, `engine.py`) |
| `__init__.py` | `GAME = GameRegistration(...)` |

Then list `my_game.GAME` in `GAMES` in `backend/app/main.py`. That mounts the
shared lobby routes (create, join, info), the WebSocket endpoint, the game's own
router, and the production SPA fallback.

What `backend/app/shared/` gives you:

- **Route guards** on the store: `store.require_room(code)`,
  `store.require_host(room, player_id, "start the game")`,
  `store.require_player(room, player_id)`. Each raises the right HTTP error.
- **Messaging** (`shared/routes/ws.py`): `broadcast(room, event, data)` and
  `send_to(room, player_id, event, data)`.
- **Narration and timing** (`shared/narration.py`): `play_intro`, `narrate`,
  `narrate_lines`, `wait_for_connection`, and `wait_event(event, timeout)` for
  "wait until everyone has acted or time runs out".
- **Room lifecycle**: put the main loop in `room.game_task`; it is cancelled if
  the host leaves. A room with other tasks overrides `background_tasks()`.

## Frontend: `frontend/src/my-game/`

| File | Holds |
|---|---|
| `main.tsx` | `mountApp(App)` plus `import "./theme.css"` |
| `theme.css` | The nine `--c-100` … `--c-900` colour variables |
| `App.tsx` | Router with `basename="/my-game"` |
| `api/http.ts` | `const api = createGameApi("/my-game/api/<xx>/games")` and typed wrappers |
| `context/`, `pages/`, `components/`, `types/` | The game itself |

Then:

1. Add `frontend/my-game.html` (copy any game's shell; change the title and script path).
2. Add `"my-game"` to `GAMES` in `frontend/vite.config.ts`.
3. Add a link in `frontend/index.html` (the main menu is hand-written).
4. Put narration audio, if any, in `frontend/public/my-game/audio/`.

## Tools

A single-user app with no lobby (like `embroidery`) exports
`TOOL = ToolRegistration(slug, router)` instead and is listed in `TOOLS`.
