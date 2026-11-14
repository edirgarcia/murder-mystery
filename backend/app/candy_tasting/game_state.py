"""Candy Tasting game state."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..shared.game_state import BaseGameRoom, GameStore
from .config import DEFAULT_CANDY_COUNT


@dataclass
class CTRoom(BaseGameRoom):
    candy_count: int = DEFAULT_CANDY_COUNT
    # 0 until the host starts; then 1..candy_count
    current_candy: int = 0
    # {player_id: {candy_number: rating}}
    ratings: dict[str, dict[int, int]] = field(default_factory=dict)
    results: dict | None = None


class CTStore(GameStore[CTRoom]):
    def __init__(self) -> None:
        super().__init__(CTRoom)


store = CTStore()
