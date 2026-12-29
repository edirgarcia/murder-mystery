# Murder Mystery Architecture

This document covers the Murder Mystery game and its puzzle engine. For the platform
layout shared by all games, see the README and [adding-a-game.md](adding-a-game.md).

## Overview

The game has two main parts: a **puzzle engine** that generates logic puzzles, and a **web layer** that manages game rooms and serves the UI.

```
Player browsers  <──WebSocket──>  FastAPI  <──>  Puzzle Engine
                 <──REST API───>          <──>  In-Memory Store
```

All state is in-memory. There's no database — restarting the server clears everything. This is intentional for a party game with short-lived sessions.

## Puzzle Engine

The engine lives in `backend/app/murder_mystery/puzzle/` and follows a pipeline:

```
schema  →  generator  →  murder  →  clues  →  selector  →  distributor
                           ↑                      ↑
                        solver  ←──────────────────┘
```

### 1. Schema (`schema.py`)

Defines the value pools for each category (nationality, house_color, drink, pet, weapon) with 10 values each. `get_schema(n)` slices the first `n` values from each active category.

**Category scaling** keeps puzzles tractable at higher player counts:

| Players | Categories                                    | Total (+ name) |
|---------|-----------------------------------------------|-----------------|
| 3-4     | weapon, nationality, drink, house_color, pet  | 6               |
| 5-6     | weapon, nationality, drink, house_color        | 5               |
| 7-10    | weapon, nationality, drink                     | 4               |

### 2. Generator (`generator.py`)

Creates a random valid solution by shuffling each category's values across `n` positions. A solution looks like:

```python
{
    "name":        ["Alice", "Bob",    "Charlie", "Diana"],
    "nationality": ["Danish", "British", "German", "Swedish"],
    "weapon":      ["Rope",  "Knife",   "Revolver", "Candlestick"],
    ...
}
```

Position `i` across all categories describes one "person" — e.g., position 0 is Alice, who is Danish, with the Rope.

### 3. Murder Chain (`murder.py`)

Randomly picks a weapon (and therefore a murderer — the person at that weapon's position). Builds a chain of 2-3 `DirectEquality` clues linking weapon → intermediate category → name:

```
"The person with the Rope drinks Coffee."
"The Coffee drinker is Alice."
```

These clues are spread across different cards so no single player can solve the murder alone.

### 4. Clue Types (`clues.py`)

Five clue types, each knowing how to constrain the solver and render as text:

| Type             | Example                                          |
|------------------|--------------------------------------------------|
| `DirectEquality` | "The Danish person lives in the Red house."      |
| `Negation`       | "The Danish person does not drink Coffee."       |
| `PositionClue`   | "The person in house 3 is British."              |
| `Adjacency`      | "The Tea drinker lives next to the Dog owner."   |
| `Ordering`       | "The Danish person lives to the left of the British person." |

`generate_candidates()` produces all valid clues from a solution (hundreds to thousands depending on `n`).

### 5. Solver (`solver.py`)

Uses Google OR-Tools CP-SAT (a C++ constraint solver) instead of pure Python. The key design choice is **inverse permutation variables**:

- Forward: `fwd[cat][pos]` = which value is at position `pos`
- Inverse: `inv[cat][val]` = which position has value `val`
- Linked via `model.AddInverse(fwd, inv)`

This makes constraints very cheap. `DirectEquality("Danish", "Red house")` becomes a single constraint: `inv["nationality"][danish_int] == inv["house_color"][red_int]`.

Solution counting uses `CpSolverSolutionCallback` with `StopSearch()` for early stopping — we only need to know if there are 0, 1, or 2+ solutions.

### 6. Selector (`selector.py`)

Greedy algorithm that picks the minimal set of clues yielding a unique solution:

1. Start with the murder chain clues
2. Sample candidates, pick the one that most reduces the solution count
3. Repeat until unique
4. Prune: try removing each non-murder clue; keep it only if removal breaks uniqueness

### 7. Distributor (`distributor.py`)

Deals clues to player cards. Always adds the next clue to whichever card currently has the fewest clues, so card sizes differ by at most 1. Murder clues are placed on separate cards first.

~20% of non-murder clues are duplicated across cards (also targeting the smallest card), so players have some overlap to verify information.

### 8. Value Mapping (`value_mapping.py`)

Bidirectional string-to-integer mapping per category. CP-SAT requires integer variables, but the rest of the codebase works with strings. This module sits between the two.

## Web Layer

### Backend API

All routes are under `/api/mm/games`. The first three and the WebSocket come from the
shared lobby (`backend/app/shared/routes/`); the rest are in `murder_mystery/routes.py`.

| Endpoint            | Method | Purpose                                         |
|---------------------|--------|-------------------------------------------------|
| ``                  | POST   | Create a game room                              |
| `/{code}/join`      | POST   | Join a room                                     |
| `/{code}`           | GET    | Room info (phase, players, round state)         |
| `/{code}/ws`        | WS     | Real-time events                                |
| `/{code}/start`     | POST   | Host starts: load a puzzle, play the intro      |
| `/{code}/begin`     | POST   | Host starts round 1 by hand (the intro does this automatically) |
| `/{code}/advance`   | POST   | Host moves to the next round, or ends after round 3 |
| `/{code}/card`      | GET    | Your clue card (clues unlock by round)          |
| `/{code}/guess`     | POST   | Submit an accusation (from round 2)             |
| `/{code}/end`       | POST   | Host ends the game                              |
| `/{code}/reset`     | POST   | Host returns a finished game to the lobby       |
| `/{code}/results`   | GET    | Leaderboard and solution (after the game ends)  |

### WebSocket Events

| Event                 | Data                                                  |
|-----------------------|-------------------------------------------------------|
| `player_joined`       | `{player_id, player_name}`                            |
| `player_disconnected` | `{player_id, player_name}`                            |
| `game_starting`       | `{message}`                                           |
| `generation_failed`   | `{error}`                                             |
| `game_started`        | `{message, murder_weapon, player_names}`              |
| `intro_narration`     | `{text, sound}` (the dashboard plays it and acks)     |
| `round_started`       | `{round, started_at, duration_seconds, total_rounds}` |
| `round_advanced`      | `{round, started_at, duration_seconds}`               |
| `guess_made`          | `{player_name, guesses_count, total_players}`         |
| `game_over`           | `{murderer, leaderboard, ...traitor-mode fields}`     |
| `game_reset`          | `{}`                                                  |
| `host_left`           | `{}`                                                  |

Clients send `ping`, `narration_ack` and `skip_intro`.

### Game State (`murder_mystery/game_state.py`)

`store` is a `GameStore[MurderRoom]`. Each `MurderRoom` extends the shared
`BaseGameRoom` (players, connections, phase, host) with the puzzle solution, cards,
round timers and guesses. Phases run `lobby` → `generating` → `playing` → `finished`.

Puzzles are normally loaded from pre-generated JSON in `murder_mystery/data/puzzles/`
and relabelled with the real player names (`puzzle/relabel.py`); set `LIVE_GENERATE`
in `config.py` to generate them on demand instead. `backend/scripts/pregenerate.py`
produces the JSON files.

### Frontend

`frontend/src/murder-mystery/` is a React SPA. Players go Home → Lobby → Game → Guess →
Result; the host runs the game from the Dashboard page. State lives in
`context/GameContext.tsx`, real-time updates come through the shared `useWebSocket`
hook, and HTTP calls go through `api/http.ts`.
