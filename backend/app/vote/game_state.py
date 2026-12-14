"""Vote game state."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..shared.game_state import BaseGameRoom, GameStore
from .config import DEFAULT_ITEM_COUNT


@dataclass
class VTRoom(BaseGameRoom):
    item_count: int = DEFAULT_ITEM_COUNT
    # 0 until the host starts; then 1..item_count
    current_item: int = 0
    # False while the host presents the item; True once rating is open
    voting_open: bool = False
    # {player_id: {item_number: rating}}
    ratings: dict[str, dict[int, int]] = field(default_factory=dict)
    results: dict | None = None


class VTStore(GameStore[VTRoom]):
    def __init__(self) -> None:
        super().__init__(VTRoom)


store = VTStore()
