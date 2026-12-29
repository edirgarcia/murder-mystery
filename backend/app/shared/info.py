"""The fields every game's lobby info response starts with."""

from __future__ import annotations

from .game_state import BaseGameRoom


def base_game_info(room: BaseGameRoom, min_players: int, max_players: int) -> dict:
    """Common info fields. Games spread this and add (or override) their own."""
    return {
        "code": room.code,
        "phase": room.phase.value,
        "players": [{"id": p.id, "name": p.name} for p in room.players],
        "min_players": min_players,
        "max_players": max_players,
        "host_name": room.host_name,
    }
