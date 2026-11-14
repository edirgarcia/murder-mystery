"""Candy Tasting game info builder."""

from __future__ import annotations

from .config import CANDY_COUNT_OPTIONS, MAX_PLAYERS, MIN_PLAYERS
from .game_state import CTRoom


def ratings_in(room: CTRoom, candy: int | None = None) -> int:
    candy = candy if candy is not None else room.current_candy
    return sum(1 for r in room.ratings.values() if candy in r)


def build_game_info(room: CTRoom) -> dict:
    return {
        "code": room.code,
        "phase": room.phase.value,
        "players": [{"id": p.id, "name": p.name} for p in room.players],
        "min_players": MIN_PLAYERS,
        "max_players": MAX_PLAYERS,
        "host_name": room.host_name,
        "candy_count": room.candy_count,
        "candy_options": list(CANDY_COUNT_OPTIONS),
        "current_candy": room.current_candy,
        "ratings_in": ratings_in(room),
        "results": room.results,
    }
