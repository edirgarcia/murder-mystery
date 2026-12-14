"""Vote game routes. The host drives the vote from the main pane."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException

from ...shared.models import GamePhase
from ...shared.routes.ws import broadcast
from ..config import MIN_PLAYERS
from ..game_state import VTRoom, store
from ..info import ratings_in
from ..models import RateRequest, StartVTRequest
from ..scoring import build_results

router = APIRouter(prefix="/api/vt/games", tags=["vt-game"])


def _get_room(code: str) -> VTRoom:
    room = store.get_room(code)
    if not room:
        raise HTTPException(status_code=404, detail="Game not found")
    return room


def _require_host(room: VTRoom, client_id: str) -> None:
    if not store.is_host(room, client_id):
        raise HTTPException(status_code=403, detail="Only the host can do that")


async def _announce_item(room: VTRoom) -> None:
    await broadcast(room, "item_changed", {
        "current_item": room.current_item,
        "item_count": room.item_count,
        "voting_open": room.voting_open,
        "ratings_in": ratings_in(room),
        "total_players": len(room.players),
    })


@router.post("/{code}/start")
async def start_game(
    code: str,
    req: StartVTRequest | None = None,
    x_player_id: str = Header(...),
) -> dict:
    req = req or StartVTRequest()
    room = _get_room(code)
    _require_host(room, x_player_id)
    if room.phase != GamePhase.LOBBY:
        raise HTTPException(status_code=400, detail="Game already started")
    if len(room.players) < MIN_PLAYERS:
        raise HTTPException(status_code=400, detail=f"Need at least {MIN_PLAYERS} players")

    room.item_count = req.item_count
    room.current_item = 1
    room.voting_open = False
    room.ratings = {p.id: {} for p in room.players}
    room.results = None
    room.phase = GamePhase.PLAYING

    await broadcast(room, "game_started", {"item_count": room.item_count})
    await _announce_item(room)
    return {"status": "started"}


@router.post("/{code}/open")
async def open_voting(code: str, x_player_id: str = Header(...)) -> dict:
    """End the presentation of the current item and let players rate it."""
    room = _get_room(code)
    _require_host(room, x_player_id)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    room.voting_open = True
    await broadcast(room, "voting_open", {"current_item": room.current_item})
    return {"status": "open"}


@router.post("/{code}/next")
async def next_item(code: str, x_player_id: str = Header(...)) -> dict:
    """Advance to the next item, or finish and reveal results after the last one."""
    room = _get_room(code)
    _require_host(room, x_player_id)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")

    if room.current_item < room.item_count:
        room.current_item += 1
        room.voting_open = False
        await _announce_item(room)
        return {"status": "next", "current_item": room.current_item}

    names = {p.id: p.name for p in room.players}
    room.results = build_results(room.ratings, names, room.item_count)
    room.phase = GamePhase.FINISHED
    await broadcast(room, "game_over", {"results": room.results})
    return {"status": "finished"}


@router.post("/{code}/rate")
async def rate_item(code: str, req: RateRequest, x_player_id: str = Header(...)) -> dict:
    room = _get_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot rate")
    if x_player_id not in room.ratings:
        raise HTTPException(status_code=404, detail="Player not found")
    if not room.voting_open:
        raise HTTPException(status_code=400, detail="Voting has not opened yet")
    if req.item != room.current_item:
        raise HTTPException(status_code=400, detail="That item is not being voted on right now")

    room.ratings[x_player_id][req.item] = req.rating
    await broadcast(room, "rating_cast", {
        "item": req.item,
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
