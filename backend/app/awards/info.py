"""Mario Kart Awards info builder."""

from __future__ import annotations

from .config import CATEGORIES, MAX_PLAYERS, MIN_PLAYERS
from .game_state import AWRoom, player_number


def build_game_info(room: AWRoom) -> dict:
    players = sorted(
        ({"id": p.id, "number": player_number(p)} for p in room.players),
        key=lambda p: p["number"],
    )
    return {
        "code": room.code,
        "phase": room.phase.value,
        "players": players,
        "min_players": MIN_PLAYERS,
        "max_players": MAX_PLAYERS,
        "host_name": room.host_name,
        "categories": [
            {"id": i, "label": l, "emoji": e, "description": d} for i, l, e, d in CATEGORIES
        ],
        "ballots_in": len(room.ballots),
        "total_awards": len(CATEGORIES),
        "revealed": room.revealed,
        "results": room.results[: room.revealed] if room.results else None,
    }
