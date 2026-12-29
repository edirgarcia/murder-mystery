"""What the platform needs to know to mount a game or a tool.

Each game package exposes one ``GAME = GameRegistration(...)`` in its
``__init__.py``; ``app.main`` collects them. Adding a game means adding the
package and listing it there (plus its slug in ``frontend/vite.config.ts``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi import APIRouter

from .game_state import GameStore


@dataclass(frozen=True)
class GameRegistration:
    """A multiplayer game: shared lobby + WebSocket, plus its own routes."""

    slug: str  # URL path segment, e.g. "murder-mystery"
    api_prefix: str  # e.g. "/api/mm/games"
    store: GameStore
    max_players: int
    info_builder: Callable[..., dict]
    router: APIRouter

    @property
    def html_file(self) -> str:
        return f"{self.slug}.html"


@dataclass(frozen=True)
class ToolRegistration:
    """A single-user app (no lobby/WebSocket) served alongside the games."""

    slug: str
    router: APIRouter

    @property
    def html_file(self) -> str:
        return f"{self.slug}.html"
