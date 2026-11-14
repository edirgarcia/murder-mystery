"""Candy Tasting game routes. The host drives the tasting from the main pane."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException

from ...shared.models import GamePhase
from ...shared.routes.ws import broadcast
from ..config import MIN_PLAYERS
from ..game_state import CTRoom, store
from ..info import ratings_in
from ..models import RateRequest, StartCTRequest
from ..scoring import build_results

router = APIRouter(prefix="/api/ct/games", tags=["ct-game"])


def _get_room(code: str) -> CTRoom:
    room = store.get_room(code)
    if not room:
        raise HTTPException(status_code=404, detail="Game not found")
    return room


def _require_host(room: CTRoom, client_id: str) -> None:
    if not store.is_host(room, client_id):
        raise HTTPException(status_code=403, detail="Only the host can do that")


async def _announce_candy(room: CTRoom) -> None:
    await broadcast(room, "candy_changed", {
        "current_candy": room.current_candy,
        "candy_count": room.candy_count,
        "ratings_in": ratings_in(room),
        "total_players": len(room.players),
    })


@router.post("/{code}/start")
async def start_game(
    code: str,
    req: StartCTRequest | None = None,
    x_player_id: str = Header(...),
) -> dict:
    req = req or StartCTRequest()
    room = _get_room(code)
    _require_host(room, x_player_id)
    if room.phase != GamePhase.LOBBY:
        raise HTTPException(status_code=400, detail="Game already started")
    if len(room.players) < MIN_PLAYERS:
        raise HTTPException(status_code=400, detail=f"Need at least {MIN_PLAYERS} players")

    room.candy_count = req.candy_count
    room.current_candy = 1
    room.ratings = {p.id: {} for p in room.players}
    room.results = None
    room.phase = GamePhase.PLAYING

    await broadcast(room, "game_started", {"candy_count": room.candy_count})
    await _announce_candy(room)
    return {"status": "started"}


@router.post("/{code}/next")
async def next_candy(code: str, x_player_id: str = Header(...)) -> dict:
    """Advance to the next candy, or finish and reveal results after the last one."""
    room = _get_room(code)
    _require_host(room, x_player_id)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")

    if room.current_candy < room.candy_count:
        room.current_candy += 1
        await _announce_candy(room)
        return {"status": "next", "current_candy": room.current_candy}

    names = {p.id: p.name for p in room.players}
    room.results = build_results(room.ratings, names, room.candy_count)
    room.phase = GamePhase.FINISHED
    await broadcast(room, "game_over", {"results": room.results})
    return {"status": "finished"}


@router.post("/{code}/rate")
async def rate_candy(code: str, req: RateRequest, x_player_id: str = Header(...)) -> dict:
    room = _get_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot rate")
    if x_player_id not in room.ratings:
        raise HTTPException(status_code=404, detail="Player not found")
    if req.candy != room.current_candy:
        raise HTTPException(status_code=400, detail="That candy is not being tasted right now")

    room.ratings[x_player_id][req.candy] = req.rating
    await broadcast(room, "rating_cast", {
        "candy": req.candy,
        "ratings_in": ratings_in(room),
        "total_players": len(room.players),
    })
    return {"status": "rated"}


@router.get("/{code}/me")
async def my_ratings(code: str, x_player_id: str = Header(...)) -> dict:
    room = _get_room(code)
    if x_player_id not in room.ratings:
        raise HTTPException(status_code=404, detail="Player not found")
    return {"ratings": {str(c): r for c, r in room.ratings[x_player_id].items()}}
