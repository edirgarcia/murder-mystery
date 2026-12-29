"""Mario Kart Awards game state."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..shared.game_state import BaseGameRoom, GameStore, Player


def player_number(player: Player) -> int:
    """Players join as 'Player N'; the unique name enforces unique numbers."""
    return int(player.name.rsplit(" ", 1)[-1])


@dataclass
class AWRoom(BaseGameRoom):
    # {player_id: {category_id: voted_player_number}} - only players who submitted
    ballots: dict[str, dict[str, int]] = field(default_factory=dict)
    results: list[dict] | None = None
    # How many awards the host has revealed so far (results are only shared once revealed)
    revealed: int = 0


store: GameStore[AWRoom] = GameStore(AWRoom)
