"""Murder mystery game routes: start, get card, guess, end, results."""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Header

from .config import API_PREFIX, LIVE_GENERATE, MIN_PLAYERS
from .game_state import GuessRecord, MurderRoom, store
from .models import (
    ClueInfo,
    GuessRequest,
    GuessResponse,
    PlayerCardResponse,
    ResultsResponse,
    StartGameRequest,
)
from .puzzle.distributor import assign_rounds, rebalance_cards_for_traitor
from .puzzle.pipeline import generate_puzzle
from .puzzle.relabel import load_puzzle
from .scoring import build_leaderboard, traitor_outcome
from ..shared.models import GamePhase
from ..shared.narration import narrate, play_intro
from ..shared.routes.ws import broadcast

logger = logging.getLogger(__name__)

router = APIRouter(prefix=API_PREFIX, tags=["mm-game"])


TOTAL_ROUNDS = 3


async def _start_round_one(room: MurderRoom) -> None:
    now = datetime.now(timezone.utc)
    room.started_at = now
    room.current_round = 1
    room.round_started_at = now
    room.timer_task = asyncio.create_task(_round_expire(room, 1))
    await broadcast(room, "round_started", {
        "round": 1,
        "started_at": now.isoformat(),
        "duration_seconds": room.round_durations[0],
        "total_rounds": TOTAL_ROUNDS,
    })


def _cancel_round_timer(room: MurderRoom) -> None:
    """Stop the round timer (a no-op when called from the timer task itself)."""
    task, room.timer_task = room.timer_task, None
    if task and not task.done() and task is not asyncio.current_task():
        task.cancel()


async def _run_mm_intro(room: MurderRoom) -> None:
    """Run intro narration, then auto-start round 1."""
    try:
        guest_names = ", ".join(p.name for p in room.players)
        narration = [
            ("A Murder Mystery", "mm-intro.mp3"),
            (f"Tonight's guests: {guest_names}", "mm-guests.mp3"),
            ("gathered for an evening of intrigue...", "mm-intrigue.mp3"),
            ("But one among them harbors a deadly secret.", "mm-secret.mp3"),
            ("Someone here is a killer.", "mm-killer.mp3"),
            (f"The weapon: {room.murder_weapon}", "mm-weapon.mp3"),
            ("Examine your clues. Find the truth.", "mm-examine.mp3"),
            ("The game is starting now.", "mm-starting.mp3"),
        ]
        # The host starts the game from the dashboard, so it is already connected.
        await play_intro(room, narration, always_wait=True)
        await _start_round_one(room)
    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception("MM intro crashed for room %s", room.code)


async def _finish_game(room: MurderRoom) -> None:
    """End the game: set phase, cancel timer, broadcast leaderboard."""
    room.phase = GamePhase.FINISHED
    _cancel_round_timer(room)

    leaderboard = build_leaderboard(room)
    data = {
        "murderer": room.murderer_name,
        "leaderboard": [e.model_dump() for e in leaderboard],
    }
    if room.traitor_mode:
        caught, correct, total = traitor_outcome(room)
        data.update(
            {
                "traitor_mode": True,
                "murderer_caught": caught,
                "detectives_correct": correct,
                "detectives_total": total,
            }
        )
    await broadcast(room, "game_over", data)


async def _advance_round(room: MurderRoom) -> None:
    """Advance to the next round, start its timer, and broadcast."""
    next_round = room.current_round + 1
    round_narration = {
        2: ("Round 2. New clues available. You may now make your accusation.", "mm-round-2.mp3"),
        3: ("Final round. This is your last chance to find the killer.", "mm-round-3.mp3"),
    }
    entry = round_narration.get(next_round)
    if entry:
        await narrate(room, *entry, always_wait=True)

    room.current_round += 1
    room.round_started_at = datetime.now(timezone.utc)
    room.timer_task = asyncio.create_task(_round_expire(room, room.current_round))

    await broadcast(room, "round_advanced", {
        "round": room.current_round,
        "started_at": room.round_started_at.isoformat(),
        "duration_seconds": room.round_durations[room.current_round - 1],
    })


async def _round_expire(room: MurderRoom, expected_round: int) -> None:
    """Sleep for the current round's duration, then advance or finish."""
    try:
        await asyncio.sleep(room.round_durations[expected_round - 1])
        if room.phase != GamePhase.PLAYING:
            return
        # Guard against race with host-triggered advance
        if room.current_round != expected_round:
            return
        if room.current_round < TOTAL_ROUNDS:
            await _advance_round(room)
        else:
            await _finish_game(room)
    except asyncio.CancelledError:
        pass


@router.post("/{code}/start")
async def start_game(
    code: str,
    req: StartGameRequest | None = None,
    x_player_id: str = Header(...),
) -> dict:
    if req is None:
        req = StartGameRequest()
    difficulty = req.difficulty.value

    room = store.require_room(code)

    store.require_host(room, x_player_id, "start the game")

    if room.phase != GamePhase.LOBBY:
        raise HTTPException(status_code=400, detail="Game already started")

    if len(room.players) < MIN_PLAYERS:
        raise HTTPException(
            status_code=400,
            detail=f"Need at least {MIN_PLAYERS} players",
        )

    room.difficulty = difficulty
    room.phase = GamePhase.GENERATING
    await broadcast(room, "game_starting", {"message": "Generating puzzle..."})

    n = len(room.players)
    player_names = [p.name for p in room.players]
    loop = asyncio.get_running_loop()

    if LIVE_GENERATE:
        logger.info("LIVE_GENERATE enabled, generating puzzle live")
        try:
            puzzle = await loop.run_in_executor(
                None, lambda: generate_puzzle(n, player_names=player_names, difficulty=difficulty)
            )
        except RuntimeError as e:
            room.phase = GamePhase.LOBBY
            await broadcast(room, "generation_failed", {"error": str(e)})
            raise HTTPException(status_code=500, detail=f"Puzzle generation failed: {e}")
    else:
        puzzle = await loop.run_in_executor(
            None, lambda: load_puzzle(n, player_names, difficulty=difficulty)
        )
        if not puzzle:
            room.phase = GamePhase.LOBBY
            await broadcast(room, "generation_failed", {"error": "No pre-generated puzzle available"})
            raise HTTPException(
                status_code=500,
                detail=f"No pre-generated puzzle for n={n} difficulty={difficulty}",
            )

    room.solution = puzzle.solution
    room.murderer_name = puzzle.murderer_name
    room.murder_weapon = puzzle.murder_weapon
    room.cards = puzzle.cards
    room.murder_clue_dicts = [c.to_dict() for c in puzzle.murder_clues]
    room.clue_round_assignments = puzzle.clue_round_assignments
    room.phase = GamePhase.PLAYING
    room.round_durations = [req.round_minutes * 60] * TOTAL_ROUNDS

    # Traitor mode: pull the solution chain off the murderer's card so they
    # can bluff, identify which player is the murderer, and re-assign rounds.
    room.traitor_mode = bool(req.traitor_mode)
    if room.traitor_mode and room.murderer_name:
        rng = random.Random()
        rebalance_cards_for_traitor(
            room.cards, puzzle.murder_clues, room.murderer_name, rng
        )
        room.clue_round_assignments = assign_rounds(
            room.cards, puzzle.murder_clues, rng=rng
        )
        murderer = next(
            (p for p in room.players if p.name == room.murderer_name), None
        )
        room.murderer_player_id = murderer.id if murderer else None

    await broadcast(room, "game_started", {
        "message": "The game has begun!",
        "murder_weapon": room.murder_weapon,
        "player_names": [p.name for p in room.players],
    })

    room.intro_task = asyncio.create_task(_run_mm_intro(room))
    return {"status": "started"}


@router.post("/{code}/begin")
async def begin_game(code: str, x_player_id: str = Header(...)) -> dict:
    """Start round 1. Called by the host after the intro sequence."""
    room = store.require_room(code)
    store.require_host(room, x_player_id, "begin the timer")
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in playing phase")
    if room.started_at:
        raise HTTPException(status_code=400, detail="Timer already started")

    await _start_round_one(room)
    return {"status": "round_started"}


@router.post("/{code}/advance")
async def advance_round(code: str, x_player_id: str = Header(...)) -> dict:
    """Host advances to next round early, or ends game if on round 3."""
    room = store.require_room(code)
    store.require_host(room, x_player_id, "advance rounds")
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in playing phase")
    if room.current_round < 1:
        raise HTTPException(status_code=400, detail="Game not started yet")

    _cancel_round_timer(room)

    if room.current_round < TOTAL_ROUNDS:
        await _advance_round(room)
        return {"status": "advanced", "round": room.current_round}
    else:
        await _finish_game(room)
        return {"status": "finished"}


@router.get("/{code}/card", response_model=PlayerCardResponse)
async def get_card(code: str, x_player_id: str = Header(...)) -> PlayerCardResponse:
    room = store.require_room(code)
    if room.phase not in (GamePhase.PLAYING, GamePhase.FINISHED):
        raise HTTPException(status_code=400, detail="Game not in progress")

    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host does not have a character card")

    player = store.get_player(room, x_player_id)
    card = room.card_for(player) if player else None
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    # Get round assignments for this player's card
    player_idx = room.players.index(player)
    round_assignments = (
        room.clue_round_assignments[player_idx]
        if room.clue_round_assignments and player_idx < len(room.clue_round_assignments)
        else None
    )

    # Show at least round 1 clues (even before begin is called)
    visible_round = max(1, room.current_round)
    # In finished phase, show all clues
    if room.phase == GamePhase.FINISHED:
        visible_round = TOTAL_ROUNDS

    clue_dicts = card.to_dict()["clues"]
    clues = []
    for i, c in enumerate(clue_dicts):
        clue_round = (
            round_assignments[i]
            if round_assignments and i < len(round_assignments)
            else 1
        )
        if clue_round <= visible_round:
            clues.append(ClueInfo(type=c["type"], text=c["text"], round=clue_round))

    if not clues and clue_dicts:
        first_clue = clue_dicts[0]
        clues.append(
            ClueInfo(type=first_clue["type"], text=first_clue["text"], round=1)
        )

    return PlayerCardResponse(
        character_name=card.character_name,
        clues=clues,
        is_murderer=room.traitor_mode and x_player_id == room.murderer_player_id,
    )


@router.post("/{code}/guess", response_model=GuessResponse)
async def make_guess(
    code: str, req: GuessRequest, x_player_id: str = Header(...)
) -> GuessResponse:
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in guess phase")

    if room.current_round < 2:
        raise HTTPException(status_code=400, detail="Accusations are not allowed until Round 2")

    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot guess")

    player = store.require_player(room, x_player_id)

    if room.traitor_mode and player.id == room.murderer_player_id:
        raise HTTPException(status_code=403, detail="The murderer cannot make an accusation")

    if player.id in room.guesses:
        raise HTTPException(status_code=400, detail="Already guessed")

    now = datetime.now(timezone.utc)
    room.guesses[player.id] = GuessRecord(suspect_name=req.suspect_name, guessed_at=now)

    await broadcast(
        room,
        "guess_made",
        {
            "player_name": player.name,
            "guesses_count": len(room.guesses),
            "total_players": len(room.players),
        },
    )

    # Auto-end once everyone who can guess has (murderer doesn't guess in traitor mode)
    expected_guessers = len(room.players)
    if room.traitor_mode and room.murderer_player_id:
        expected_guessers -= 1
    if len(room.guesses) >= expected_guessers:
        await _finish_game(room)

    return GuessResponse(
        status="locked_in",
        guessed_at=now.isoformat(),
    )


@router.post("/{code}/end")
async def end_game(code: str, x_player_id: str = Header(...)) -> dict:
    room = store.require_room(code)
    store.require_host(room, x_player_id, "end the game")
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")

    await _finish_game(room)
    return {"status": "finished"}


@router.post("/{code}/reset")
async def reset_game(code: str, x_player_id: str = Header(...)) -> dict:
    """Reset a finished game back to lobby, keeping players and room code."""
    room = store.require_room(code)
    store.require_host(room, x_player_id, "reset the game")
    if room.phase != GamePhase.FINISHED:
        raise HTTPException(status_code=400, detail="Game is not finished")

    room.cancel_background_tasks()
    room.timer_task = None
    room.intro_task = None

    # Clear game-specific state, keep players/connections/code
    room.phase = GamePhase.LOBBY
    room.solution = None
    room.murderer_name = None
    room.murder_weapon = None
    room.cards = None
    room.murder_clue_dicts = None
    room.clue_round_assignments = None
    room.difficulty = None
    room.started_at = None
    room.round_started_at = None
    room.current_round = 0
    room.guesses = {}
    room.narration_ack = None
    room.traitor_mode = False
    room.murderer_player_id = None

    await broadcast(room, "game_reset", {})
    return {"status": "reset"}


@router.get("/{code}/results", response_model=ResultsResponse)
async def get_results(code: str) -> ResultsResponse:
    room = store.require_room(code)
    if room.phase != GamePhase.FINISHED:
        raise HTTPException(status_code=400, detail="Game not finished yet")

    leaderboard = build_leaderboard(room)
    caught = correct = total = None
    if room.traitor_mode:
        caught, correct, total = traitor_outcome(room)
    return ResultsResponse(
        murderer_name=room.murderer_name or "",
        murder_weapon=room.murder_weapon or "",
        leaderboard=leaderboard,
        murder_clues=[
            ClueInfo(type=c["type"], text=c["text"])
            for c in (room.murder_clue_dicts or [])
        ],
        traitor_mode=room.traitor_mode,
        murderer_caught=caught,
        detectives_correct=correct or 0,
        detectives_total=total or 0,
    )
