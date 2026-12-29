"""Mario Kart Awards info builder."""

from __future__ import annotations

from ..shared.info import base_game_info
from .config import CATEGORIES, MAX_PLAYERS, MIN_PLAYERS
from .game_state import AWRoom, player_number


def build_game_info(room: AWRoom) -> dict:
    players = sorted(
        ({"id": p.id, "number": player_number(p)} for p in room.players),
        key=lambda p: p["number"],
    )
    return {
        **base_game_info(room, MIN_PLAYERS, MAX_PLAYERS),
        "players": players,
        "categories": [
            {"id": i, "label": l, "emoji": e, "description": d} for i, l, e, d in CATEGORIES
        ],
        "ballots_in": len(room.ballots),
        "total_awards": len(CATEGORIES),
        "revealed": room.revealed,
        "results": room.results[: room.revealed] if room.results else None,
    }
