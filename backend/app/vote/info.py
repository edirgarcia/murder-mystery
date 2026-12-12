"""Vote game info builder."""

from __future__ import annotations

from .config import ITEM_COUNT_OPTIONS, MAX_PLAYERS, MIN_PLAYERS
from .game_state import VTRoom


def ratings_in(room: VTRoom, item: int | None = None) -> int:
    item = item if item is not None else room.current_item
    return sum(1 for r in room.ratings.values() if item in r)


def build_game_info(room: VTRoom) -> dict:
    return {
        "code": room.code,
        "phase": room.phase.value,
        "players": [{"id": p.id, "name": p.name} for p in room.players],
        "min_players": MIN_PLAYERS,
        "max_players": MAX_PLAYERS,
        "host_name": room.host_name,
        "item_count": room.item_count,
        "item_options": list(ITEM_COUNT_OPTIONS),
        "current_item": room.current_item,
        "voting_open": room.voting_open,
        "ratings_in": ratings_in(room),
        "results": room.results,
    }
