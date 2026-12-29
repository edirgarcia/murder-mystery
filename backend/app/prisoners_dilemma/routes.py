"""Prisoner's Dilemma game routes and loop."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException

from .config import (
    API_PREFIX,
    ACCUSATION_SECONDS,
    MAX_PLAYERS,
    MIN_PLAYERS,
    REVEAL_SECONDS,
    TOTAL_ROUNDS,
    VOTE_SECONDS,
)
from .game_logic import (
    assign_teams_and_spies,
    public_players,
    resolve_accusations,
    resolve_round,
    winner_for_scores,
)
from .game_state import PDRoom, store
from .models import (
    AccusationRequest,
    PDPrivateState,
    StartPDRequest,
    TeamColor,
    VoteRequest,
)
from ..shared.models import GamePhase
from ..shared.narration import play_intro, wait_event, wait_for_connection
from ..shared.routes.ws import broadcast, send_to

logger = logging.getLogger(__name__)

router = APIRouter(prefix=API_PREFIX, tags=["pd-game"])


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _set_vote_end(room: PDRoom) -> None:
    room.voting_ends_at = (_utc_now() + timedelta(seconds=room.voting_seconds)).isoformat()


def _set_accusation_end(room: PDRoom) -> None:
    room.accusation_ends_at = (_utc_now() + timedelta(seconds=room.accusation_seconds)).isoformat()


def _player_private_state(room: PDRoom, player_id: str) -> PDPrivateState:
    game_player = room.game_players.get(player_id)
    if not game_player:
        raise HTTPException(status_code=404, detail="Player not found")
    return PDPrivateState(
        player_id=game_player.id,
        player_name=game_player.name,
        team=game_player.team,
        is_spy=game_player.is_spy,
        spy_active=game_player.spy_active,
        sabotage_charges=game_player.sabotage_charges,
    )


@router.post("/{code}/start")
async def start_game(
    code: str,
    req: StartPDRequest | None = None,
    x_player_id: str = Header(...),
) -> dict:
    if req is None:
        req = StartPDRequest(
            voting_seconds=VOTE_SECONDS,
            accusation_seconds=ACCUSATION_SECONDS,
        )

    room = store.require_room(code)
    store.require_host(room, x_player_id, "start the game")
    if room.phase != GamePhase.LOBBY:
        raise HTTPException(status_code=400, detail="Game already started")
    if len(room.players) < MIN_PLAYERS:
        raise HTTPException(status_code=400, detail=f"Need at least {MIN_PLAYERS} players")

    room.game_players = assign_teams_and_spies(room.players)
    room.team_scores = {
        TeamColor.RED: 0,
        TeamColor.BLUE: 0,
    }
    room.current_round = 0
    room.total_rounds = TOTAL_ROUNDS
    room.round_phase = None
    room.current_votes = {}
    room.sabotage_requests = {}
    room.current_accusations = {}
    room.voting_ends_at = None
    room.accusation_ends_at = None
    room.winner = None
    room.voting_seconds = req.voting_seconds
    room.accusation_seconds = req.accusation_seconds
    room.phase = GamePhase.PLAYING

    for player in room.players:
        private_state = _player_private_state(room, player.id)
        await send_to(room, player.id, "role_assigned", private_state.model_dump(mode="json"))

    await broadcast(room, "game_started", {
        "message": "Prisoner's Dilemma game started",
        "players": public_players(room),
        "team_scores": {
            TeamColor.RED.value: 0,
            TeamColor.BLUE.value: 0,
        },
        "total_rounds": room.total_rounds,
        "voting_seconds": room.voting_seconds,
        "accusation_seconds": room.accusation_seconds,
        "max_players": MAX_PLAYERS,
    })

    room.game_task = asyncio.create_task(_run_intro(room))
    return {"status": "started"}


@router.get("/{code}/me", response_model=PDPrivateState)
async def get_private_state(code: str, x_player_id: str = Header(...)) -> PDPrivateState:
    room = store.require_room(code)
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host does not have a private player state")
    if room.phase == GamePhase.LOBBY:
        raise HTTPException(status_code=400, detail="Game has not started yet")
    return _player_private_state(room, x_player_id)


@router.post("/{code}/vote")
async def submit_vote(
    code: str,
    req: VoteRequest,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if room.round_phase != "voting":
        raise HTTPException(status_code=400, detail="Not in voting phase")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot vote")
    if x_player_id in room.current_votes:
        raise HTTPException(status_code=400, detail="Already voted")

    player = room.game_players.get(x_player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")

    if req.sabotage:
        if not player.is_spy or not player.spy_active:
            raise HTTPException(status_code=403, detail="Only the active spy can sabotage")
        if player.sabotage_charges <= 0:
            raise HTTPException(status_code=400, detail="No sabotage charges remaining")

    room.current_votes[x_player_id] = req.choice.value
    room.sabotage_requests[x_player_id] = req.sabotage

    await broadcast(room, "vote_cast", {
        "votes_in": len(room.current_votes),
        "total_players": len(room.players),
    })

    if len(room.current_votes) >= len(room.players) and room.vote_complete:
        room.vote_complete.set()

    return {"status": "voted"}


@router.post("/{code}/accuse")
async def submit_accusation(
    code: str,
    req: AccusationRequest,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if room.round_phase != "accusation":
        raise HTTPException(status_code=400, detail="Not in accusation phase")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot accuse")
    if x_player_id in room.current_accusations:
        raise HTTPException(status_code=400, detail="Already submitted accusation")

    player = room.game_players.get(x_player_id)
    if not player or player.team is None:
        raise HTTPException(status_code=404, detail="Player not found")

    target_id = req.target_id
    if req.accuse:
        if target_id == x_player_id:
            raise HTTPException(status_code=400, detail="Cannot accuse yourself")
        target = room.game_players.get(target_id or "")
        if not target:
            raise HTTPException(status_code=400, detail="Target not found")
        # Spies accuse the opposite team (their display team); regular players accuse their own team
        expected_target_team = (
            (TeamColor.BLUE if player.team == TeamColor.RED else TeamColor.RED)
            if player.is_spy
            else player.team
        )
        if target.team != expected_target_team:
            raise HTTPException(status_code=400, detail="Invalid accusation target")

    room.current_accusations[x_player_id] = target_id if req.accuse else None

    await broadcast(room, "accusation_cast", {
        "accusations_in": len(room.current_accusations),
        "total_players": len(room.players),
    })

    if len(room.current_accusations) >= len(room.players) and room.accusation_complete:
        room.accusation_complete.set()

    return {"status": "submitted"}


async def _run_intro(room: PDRoom) -> None:
    """Play intro narration, then hand off to the game loop."""
    try:
        await wait_for_connection(room)

        narration = [
            ("Welcome to Double Trust.", "pd-welcome.mp3"),
            ("You'll be split into two teams: Red and Blue.", "pd-teams.mp3"),
            ("Each round, your team must decide: Trust or Betray.", "pd-decide.mp3"),
            ("If both teams trust, everyone gains points.", "pd-both-trust.mp3"),
            ("If both betray, everyone loses.", "pd-both-betray.mp3"),
            ("But if one team betrays while the other trusts, the betrayers win big.", "pd-one-betrays.mp3"),
            ("Here's the twist: there's a hidden spy on each team.", "pd-spy.mp3"),
            ("Spies can sabotage their own team's vote, flipping the outcome.", "pd-sabotage.mp3"),
            ("After each round, you can accuse a teammate of being the spy.", "pd-accuse.mp3"),
            ("Check your phone now to see your role.", "pd-check-role.mp3"),
            ("The game begins!", "pd-begin.mp3"),
        ]
        await play_intro(room, narration)

        await broadcast(room, "intro_done", {})
        await _run_game(room)
    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception("PD intro crashed for room %s", room.code)


async def _run_game(room: PDRoom) -> None:
    try:
        for round_number in range(1, room.total_rounds + 1):
            if room.phase != GamePhase.PLAYING:
                break

            room.current_round = round_number
            room.round_phase = "voting"
            room.current_votes = {}
            room.sabotage_requests = {}
            room.vote_complete = asyncio.Event()
            _set_vote_end(room)

            await broadcast(room, "round_started", {
                "round": room.current_round,
                "total_rounds": room.total_rounds,
                "round_phase": room.round_phase,
                "voting_ends_at": room.voting_ends_at,
                "team_scores": {
                    team.value: score for team, score in room.team_scores.items()
                },
                "players": public_players(room),
            })

            remaining = (datetime.fromisoformat(room.voting_ends_at) - _utc_now()).total_seconds()
            await wait_event(room.vote_complete, remaining)

            room.vote_complete = None
            room.voting_ends_at = None
            room.round_phase = "reveal"
            round_result = resolve_round(room)
            round_result["reveal_ends_at"] = (
                _utc_now() + timedelta(seconds=REVEAL_SECONDS)
            ).isoformat()
            await broadcast(room, "round_result", round_result)

            room.round_phase = "accusation"
            room.current_accusations = {}
            room.accusation_complete = asyncio.Event()
            _set_accusation_end(room)

            await broadcast(room, "accusation_started", {
                "round": room.current_round,
                "accusation_ends_at": room.accusation_ends_at,
                "players": public_players(room),
            })

            remaining = (datetime.fromisoformat(room.accusation_ends_at) - _utc_now()).total_seconds()
            await wait_event(room.accusation_complete, remaining)

            room.accusation_complete = None
            room.accusation_ends_at = None
            room.round_phase = "reveal"
            accusation_result = resolve_accusations(room)
            accusation_result["reveal_ends_at"] = (
                _utc_now() + timedelta(seconds=REVEAL_SECONDS)
            ).isoformat()
            await broadcast(room, "accusation_result", accusation_result)

            for player in room.players:
                await send_to(
                    room,
                    player.id,
                    "private_state",
                    _player_private_state(room, player.id).model_dump(mode="json"),
                )

            await asyncio.sleep(REVEAL_SECONDS)

        room.phase = GamePhase.FINISHED
        room.round_phase = None
        room.winner = winner_for_scores(room.team_scores)
        await broadcast(room, "game_over", {
            "winner": room.winner,
            "team_scores": {
                team.value: score for team, score in room.team_scores.items()
            },
            "players": public_players(room),
            "spies": {
                team.value: {
                    "player_id": spy.id,
                    "player_name": spy.name,
                    "exposed": spy.spy_exposed,
                }
                for team in (TeamColor.RED, TeamColor.BLUE)
                for spy in room.game_players.values()
                if spy.team == team and spy.is_spy
            },
        })
    finally:
        room.game_task = None
