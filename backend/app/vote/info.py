"""Vote game info builder."""

from __future__ import annotations

from ..shared.info import base_game_info
from .config import ITEM_COUNT_OPTIONS, MAX_PLAYERS, MIN_PLAYERS
from .game_state import VTRoom


def ratings_in(room: VTRoom, item: int | None = None) -> int:
    item = item if item is not None else room.current_item
    return sum(1 for r in room.ratings.values() if item in r)


def build_game_info(room: VTRoom) -> dict:
    return {
        **base_game_info(room, MIN_PLAYERS, MAX_PLAYERS),
        "item_count": room.item_count,
        "item_options": list(ITEM_COUNT_OPTIONS),
        "current_item": room.current_item,
        "voting_open": room.voting_open,
        "ratings_in": ratings_in(room),
        "results": room.results,
    }
