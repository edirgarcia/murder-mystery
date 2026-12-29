"""Shared in-memory game store.

Manages game rooms, players, and connections. Ephemeral -- all data
is lost on server restart, which is fine for a party game.
"""

from __future__ import annotations

import asyncio
import random
import string
from dataclasses import dataclass, field

from fastapi import HTTPException, WebSocket

from .config import ROOM_CODE_LENGTH
from .models import GamePhase


@dataclass
class Player:
    id: str
    name: str


@dataclass
class BaseGameRoom:
    code: str
    phase: GamePhase = GamePhase.LOBBY
    host_id: str = ""
    host_name: str = ""
    players: list[Player] = field(default_factory=list)
    # WebSocket connections: {client_id: WebSocket}
    connections: dict[str, WebSocket] = field(default_factory=dict)
    # Set while intro narration is running; .set() to skip the remaining lines
    skip_intro: asyncio.Event | None = None
    # Pending teardown when the host disconnects (cancelled if host reconnects)
    host_teardown_task: asyncio.Task | None = None
    # Set by the dashboard when the current narration line finished playing
    narration_ack: asyncio.Event | None = None
    # The game's main loop, if it has one
    game_task: asyncio.Task | None = None

    def background_tasks(self) -> list[asyncio.Task | None]:
        """Tasks to cancel when the room is torn down. Override to add more."""
        return [self.game_task]

    def cancel_background_tasks(self) -> None:
        for task in self.background_tasks():
            if task is not None and not task.done():
                task.cancel()


class GameStore[T: BaseGameRoom]:
    """Generic in-memory store for game rooms."""

    def __init__(self, room_factory: type[T]) -> None:
        self._rooms: dict[str, T] = {}
        self._room_factory = room_factory

    def _generate_code(self) -> str:
        while True:
            code = "".join(
                random.choices(string.ascii_uppercase, k=ROOM_CODE_LENGTH)
            )
            if code not in self._rooms:
                return code

    def create_room(self) -> T:
        code = self._generate_code()
        room = self._room_factory(code=code)
        self._rooms[code] = room
        return room

    def get_room(self, code: str) -> T | None:
        return self._rooms.get(code.upper())

    def delete_room(self, code: str) -> None:
        self._rooms.pop(code.upper(), None)

    def set_host(self, room: T, name: str) -> str:
        host_id = f"h_{random.randint(10000, 99999)}"
        room.host_id = host_id
        room.host_name = name
        return host_id

    def add_player(self, room: T, name: str) -> Player:
        player_id = f"p_{random.randint(10000, 99999)}"
        player = Player(id=player_id, name=name)
        room.players.append(player)
        return player

    def get_player(self, room: T, player_id: str) -> Player | None:
        for p in room.players:
            if p.id == player_id:
                return p
        return None

    def is_host(self, room: T, client_id: str) -> bool:
        return room.host_id == client_id

    # --- Route guards: look something up or fail the request ---

    def require_room(self, code: str) -> T:
        room = self.get_room(code)
        if room is None:
            raise HTTPException(status_code=404, detail="Game not found")
        return room

    def require_host(self, room: T, client_id: str, action: str = "do that") -> None:
        if not self.is_host(room, client_id):
            raise HTTPException(status_code=403, detail=f"Only the host can {action}")

    def require_player(self, room: T, player_id: str) -> Player:
        player = self.get_player(room, player_id)
        if player is None:
            raise HTTPException(status_code=404, detail="Player not found")
        return player
