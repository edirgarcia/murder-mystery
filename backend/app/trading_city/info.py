"""Trading City game info builder (lobby GET response)."""

from __future__ import annotations

import time

from ..shared.info import base_game_info
from .config import MAX_PLAYERS, MIN_PLAYERS
from .game_state import TCRoom
from .views import public_view


def build_game_info(room: TCRoom) -> dict:
    return {
        **base_game_info(room, MIN_PLAYERS, MAX_PLAYERS),
        "state": public_view(room.game, room.deadline, time.time(), room.ready) if room.game else None,
    }
