"""FastAPI application entry point."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import (
    awards,
    basta,
    embroidery,
    funny_questions,
    murder_mystery,
    prisoners_dilemma,
    trading_city,
    vote,
    werewolf,
)
from .shared.config import CORS_ORIGINS
from .shared.registry import GameRegistration, ToolRegistration
from .shared.routes.lobby import create_lobby_router
from .shared.routes.ws import create_ws_router

# Every game and tool the platform serves. To add one: create its package
# (exporting GAME or TOOL) and list it here, then add its slug to
# frontend/vite.config.ts. See docs/adding-a-game.md.
GAMES: tuple[GameRegistration, ...] = (
    murder_mystery.GAME,
    funny_questions.GAME,
    werewolf.GAME,
    prisoners_dilemma.GAME,
    basta.GAME,
    trading_city.GAME,
    vote.GAME,
    awards.GAME,
)

TOOLS: tuple[ToolRegistration, ...] = (embroidery.TOOL,)

app = FastAPI(title="Party Games Platform", version="0.2.0")

# In production, the frontend sends requests like /murder-mystery/api/mm/games/...
# (Vite dev proxy strips the game prefix; this middleware does the same in prod.)
# Must be a raw ASGI middleware so it applies to both HTTP and WebSocket connections.
_GAME_PREFIX_RE = re.compile(
    r"^/(" + "|".join(re.escape(g.slug) for g in (*GAMES, *TOOLS)) + r")(/api/.*)"
)


class StripGamePrefixMiddleware:
    """Strip game path prefix for both HTTP and WebSocket requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            m = _GAME_PREFIX_RE.match(scope["path"])
            if m:
                scope["path"] = m.group(2)
        await self.app(scope, receive, send)


app.add_middleware(StripGamePrefixMiddleware)


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for _g in GAMES:
    app.include_router(create_lobby_router(_g.store, _g.max_players, _g.info_builder, _g.api_prefix))
    app.include_router(_g.router)
    app.include_router(create_ws_router(_g.store, _g.api_prefix))

for _t in TOOLS:
    app.include_router(_t.router)


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


# --- Static file serving (production only) ---
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

if STATIC_DIR.is_dir():
    # SPA fallback: serve each game's HTML for its client-side routes
    _SPA_GAMES = {g.slug: g.html_file for g in (*GAMES, *TOOLS)}

    @app.get("/")
    async def root_index():
        return FileResponse(STATIC_DIR / "index.html")

    # Serve game-specific audio files before SPA catch-all
    for _game in _SPA_GAMES:
        _audio_dir = STATIC_DIR / _game / "audio"
        if _audio_dir.is_dir():
            app.mount(f"/{_game}/audio", StaticFiles(directory=_audio_dir), name=f"{_game}-audio")

    for _game, _html in _SPA_GAMES.items():

        def _make_handler(html_file: str):
            async def _handler():
                return FileResponse(STATIC_DIR / html_file)
            return _handler

        app.get(f"/{_game}/{{path:path}}")(_make_handler(_html))

    # Serve Vite build assets (JS, CSS, images)
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")
