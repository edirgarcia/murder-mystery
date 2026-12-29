"""Mario Kart Awards routes. Players submit one ballot; the host reveals results."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException

from ..shared.models import GamePhase
from ..shared.routes.ws import broadcast
from .config import API_PREFIX, CATEGORY_IDS, MIN_PLAYERS
from .game_state import player_number, store
from .models import BallotRequest
from .scoring import build_results

router = APIRouter(prefix=API_PREFIX, tags=["aw-game"])


@router.post("/{code}/start")
async def start_game(code: str, x_player_id: str = Header(...)) -> dict:
    room = store.require_room(code)
    store.require_host(room, x_player_id)
    if room.phase != GamePhase.LOBBY:
        raise HTTPException(status_code=400, detail="Game already started")
    if len(room.players) < MIN_PLAYERS:
        raise HTTPException(status_code=400, detail=f"Need at least {MIN_PLAYERS} players")

    room.ballots = {}
    room.results = None
    room.phase = GamePhase.PLAYING
    await broadcast(room, "game_started", {"total_players": len(room.players)})
    return {"status": "started"}


@router.post("/{code}/ballot")
async def submit_ballot(code: str, req: BallotRequest, x_player_id: str = Header(...)) -> dict:
    """Submit (or replace) a ballot until the host reveals results."""
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Voting is not open")
    me = store.require_player(room, x_player_id)

    valid_numbers = {player_number(p) for p in room.players}
    ballot: dict[str, int] = {}
    for cat_id, number in req.votes.items():
        if cat_id not in CATEGORY_IDS:
            raise HTTPException(status_code=400, detail=f"Unknown award: {cat_id}")
        if number is None:
            continue
        if number == player_number(me):
            raise HTTPException(status_code=400, detail="You can't vote for yourself")
        if number not in valid_numbers:
            raise HTTPException(status_code=400, detail=f"Player {number} is not in this game")
        ballot[cat_id] = number

    room.ballots[x_player_id] = ballot
    await broadcast(room, "ballot_cast", {
        "ballots_in": len(room.ballots),
        "total_players": len(room.players),
    })
    return {"status": "submitted"}


@router.get("/{code}/me")
async def my_ballot(code: str, x_player_id: str = Header(...)) -> dict:
    room = store.require_room(code)
    if not store.get_player(room, x_player_id):
        raise HTTPException(status_code=404, detail="Player not found")
    ballot = room.ballots.get(x_player_id)
    return {"submitted": ballot is not None, "votes": ballot or {}}


@router.post("/{code}/finish")
async def finish(code: str, x_player_id: str = Header(...)) -> dict:
    room = store.require_room(code)
    store.require_host(room, x_player_id)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")

    room.results = build_results(room.ballots)
    room.revealed = 0
    room.phase = GamePhase.FINISHED
    await broadcast(room, "game_over", {"total": len(room.results)})
    return {"status": "finished"}


@router.post("/{code}/reveal")
async def reveal_next(code: str, x_player_id: str = Header(...)) -> dict:
    """Reveal the next award to everyone."""
    room = store.require_room(code)
    store.require_host(room, x_player_id)
    if room.phase != GamePhase.FINISHED or room.results is None:
        raise HTTPException(status_code=400, detail="Voting hasn't finished")
    if room.revealed >= len(room.results):
        raise HTTPException(status_code=400, detail="All awards already revealed")

    room.revealed += 1
    await broadcast(room, "award_revealed", {
        "result": room.results[room.revealed - 1],
        "revealed": room.revealed,
        "total": len(room.results),
    })
    return {"status": "revealed", "revealed": room.revealed}
