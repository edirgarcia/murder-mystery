"""Basta game routes: start, submit answers, scores."""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException

from ..shared.game_state import Player
from ..shared.models import GamePhase
from ..shared.narration import wait_event
from ..shared.routes.ws import broadcast
from .config import (
    API_PREFIX,
    DEFAULT_CATEGORIES,
    DEFAULT_LETTERS,
    MIN_PLAYERS,
    REVEAL_SECONDS,
    REVIEW_SECONDS,
    VETOES_REQUIRED,
)
from .game_state import BastaRoom, store
from .models import StartBastaRequest, SubmitAnswersRequest, VetoRequest
from .rounds import (
    clean_answers,
    flush_missing_drafts,
    players_with_answer,
    review_answers,
    serialize_round_result,
    vetoed_answers,
    winner_name,
    word_veto_counts,
)
from .scoring import answer_starts_with_letter, normalize_text, score_round

logger = logging.getLogger(__name__)

router = APIRouter(prefix=API_PREFIX, tags=["basta-game"])

# In host-paced mode, move on anyway if the host goes quiet this long.
HOST_PACED_TIMEOUT_SECONDS = 300


def _clean_categories(categories: list[str] | None) -> list[str]:
    if not categories:
        return list(DEFAULT_CATEGORIES)
    return categories


def _choose_letter(room: BastaRoom) -> str:
    available = [letter for letter in DEFAULT_LETTERS if letter not in room.used_letters]
    if not available:
        room.used_letters = []
        available = list(DEFAULT_LETTERS)
    letter = random.choice(available)
    room.used_letters.append(letter)
    return letter


def _review_payload(room: BastaRoom) -> dict:
    category_index = room.review_category_index or 0
    category = room.categories[category_index]
    return {
        "round": room.current_round,
        "letter": room.current_letter,
        "category_index": category_index,
        "category_count": len(room.categories),
        "category": category,
        "review_seconds": REVIEW_SECONDS,
        "vetoes_required": VETOES_REQUIRED,
        "answers": review_answers(room, category),
    }


def _reviewed_category(room: BastaRoom, requested: str) -> str:
    """The category under review, checked against the one the client named."""
    if room.review_category_index is None:
        raise HTTPException(status_code=400, detail="No category is being reviewed")
    category = room.categories[room.review_category_index]
    if requested != category:
        raise HTTPException(status_code=400, detail="That category is not being reviewed")
    return category


async def _broadcast_veto_update(room: BastaRoom, category: str, target: Player) -> int:
    """Tell everyone the new veto count for the target's answer. Returns that count."""
    answer = room.current_answers.get(target.id, {}).get(category, "").strip()
    veto_count = word_veto_counts(room, category).get(normalize_text(answer), 0)
    await broadcast(
        room,
        "veto_update",
        {
            "category": category,
            "target_player_id": target.id,
            "target_player_name": target.name,
            "affected_player_ids": players_with_answer(room, category, answer),
            "veto_count": veto_count,
        },
    )
    return veto_count


@router.post("/{code}/reset")
async def reset_game(
    code: str,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    store.require_host(room, x_player_id, "reset")
    if room.phase != GamePhase.FINISHED:
        raise HTTPException(status_code=400, detail="Game is not finished")

    room.cancel_background_tasks()
    room.game_task = None

    room.phase = GamePhase.LOBBY
    room.scores = {}
    room.current_round = 0
    room.round_phase = None
    room.categories = list(DEFAULT_CATEGORIES)
    room.current_letter = None
    room.used_letters = []
    room.current_answers = {}
    room.current_drafts = {}
    room.current_vetoes = {}
    room.review_category_index = None
    room.round_complete = None
    room.round_timer_started = None
    room.review_advance = None
    room.next_round = None
    room.round_ends_at = None
    room.last_round_result = None
    room.winner = None

    await broadcast(room, "game_reset", {})
    return {"status": "reset"}


@router.post("/{code}/start")
async def start_game(
    code: str,
    req: StartBastaRequest | None = None,
    x_player_id: str = Header(...),
) -> dict:
    if req is None:
        req = StartBastaRequest()

    room = store.require_room(code)
    store.require_host(room, x_player_id, "start the game")
    if room.phase != GamePhase.LOBBY:
        raise HTTPException(status_code=400, detail="Game already started")
    if len(room.players) < MIN_PLAYERS:
        raise HTTPException(
            status_code=400,
            detail=f"Need at least {MIN_PLAYERS} players",
        )

    room.categories = _clean_categories(req.categories)
    room.rounds_to_play = req.rounds_to_play
    room.round_seconds = req.round_seconds
    room.host_paced = req.host_paced
    room.scores = {p.id: 0 for p in room.players}
    room.current_round = 0
    room.used_letters = []
    room.current_answers = {}
    room.current_drafts = {}
    room.current_vetoes = {}
    room.review_category_index = None
    room.review_advance = None
    room.last_round_result = None
    room.winner = None
    room.phase = GamePhase.PLAYING

    room.game_task = asyncio.create_task(_run_game(room))

    await broadcast(
        room,
        "game_started",
        {
            "categories": room.categories,
            "rounds_to_play": room.rounds_to_play,
            "round_seconds": room.round_seconds,
            "host_paced": room.host_paced,
        },
    )

    return {"status": "started"}


@router.post("/{code}/answers")
async def submit_answers(
    code: str,
    req: SubmitAnswersRequest,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if room.round_phase != "answering":
        raise HTTPException(status_code=400, detail="Not in answering phase")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot submit answers")

    player = store.require_player(room, x_player_id)
    if player.id in room.current_answers:
        raise HTTPException(status_code=400, detail="Answers already submitted")

    missing_categories = [
        category
        for category in room.categories
        if not req.answers.get(category, "").strip()
    ]
    if missing_categories and not req.auto_submit:
        raise HTTPException(
            status_code=400,
            detail="Answer every category before calling Basta",
        )

    wrong_letter_categories = [
        category
        for category in room.categories
        if not answer_starts_with_letter(
            req.answers.get(category, ""),
            room.current_letter or "",
        )
    ]
    if wrong_letter_categories and not req.auto_submit:
        raise HTTPException(
            status_code=400,
            detail=f"Every answer must start with {room.current_letter}",
        )

    if req.auto_submit and room.round_ends_at is None:
        raise HTTPException(
            status_code=400,
            detail="Auto-submit is only available after Basta is called",
        )

    room.current_answers[player.id] = clean_answers(room, req.answers)

    if room.round_ends_at is None and not req.auto_submit:
        round_ends_at = datetime.now(timezone.utc) + timedelta(
            seconds=room.round_seconds
        )
        room.round_ends_at = round_ends_at.isoformat()
        if room.round_timer_started:
            room.round_timer_started.set()
        await broadcast(
            room,
            "basta_called",
            {
                "player_id": player.id,
                "player_name": player.name,
                "round_ends_at": room.round_ends_at,
                "round_seconds": room.round_seconds,
            },
        )

    await broadcast(
        room,
        "answers_submitted",
        {
            "player_id": player.id,
            "player_name": player.name,
            "submissions_in": len(room.current_answers),
            "total_players": len(room.players),
        },
    )

    if len(room.current_answers) >= len(room.players) and room.round_complete:
        room.round_complete.set()

    return {"status": "submitted"}


@router.post("/{code}/draft")
async def save_draft(
    code: str,
    req: SubmitAnswersRequest,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if room.round_phase != "answering":
        raise HTTPException(status_code=400, detail="Not in answering phase")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot save answers")

    player = store.require_player(room, x_player_id)
    if player.id in room.current_answers:
        return {"status": "ignored"}

    room.current_drafts[player.id] = clean_answers(room, req.answers)
    return {"status": "saved"}


@router.post("/{code}/veto")
async def veto_answer(
    code: str,
    req: VetoRequest,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if room.round_phase != "review":
        raise HTTPException(status_code=400, detail="Not in review phase")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot veto answers")

    voter = store.require_player(room, x_player_id)
    target = store.get_player(room, req.target_player_id)
    if not target:
        raise HTTPException(status_code=400, detail="Invalid answer target")
    if target.id == voter.id:
        raise HTTPException(status_code=400, detail="You cannot veto your own answer")

    category = _reviewed_category(room, req.category)
    if not room.current_answers.get(target.id, {}).get(category, "").strip():
        raise HTTPException(status_code=400, detail="There is no answer to veto")

    room.current_vetoes.setdefault(category, {}).setdefault(target.id, set()).add(voter.id)
    veto_count = await _broadcast_veto_update(room, category, target)
    return {"status": "vetoed", "veto_count": veto_count}


@router.post("/{code}/unveto")
async def unveto_answer(
    code: str,
    req: VetoRequest,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if room.round_phase != "review":
        raise HTTPException(status_code=400, detail="Not in review phase")
    if store.is_host(room, x_player_id):
        raise HTTPException(status_code=403, detail="Host cannot veto answers")

    voter = store.require_player(room, x_player_id)
    target = store.get_player(room, req.target_player_id)
    if not target:
        raise HTTPException(status_code=400, detail="Invalid answer target")

    category = _reviewed_category(room, req.category)
    room.current_vetoes.get(category, {}).get(target.id, set()).discard(voter.id)
    veto_count = await _broadcast_veto_update(room, category, target)
    return {"status": "unvetoed", "veto_count": veto_count}


@router.post("/{code}/next")
async def next_round(
    code: str,
    x_player_id: str = Header(...),
) -> dict:
    room = store.require_room(code)
    store.require_host(room, x_player_id, "advance")
    if room.phase != GamePhase.PLAYING:
        raise HTTPException(status_code=400, detail="Game not in progress")
    if room.round_phase == "review" and room.review_advance:
        room.review_advance.set()
        return {"status": "ok"}
    if room.next_round:
        room.next_round.set()
    return {"status": "ok"}


async def _run_game(room: BastaRoom) -> None:
    """Main game loop: letter/category answers -> score -> reveal -> repeat."""
    try:
        while room.phase == GamePhase.PLAYING and room.current_round < room.rounds_to_play:
            room.current_round += 1
            room.current_letter = _choose_letter(room)
            room.current_answers = {}
            room.current_drafts = {}
            room.current_vetoes = {}
            room.review_category_index = None
            room.review_advance = None
            room.last_round_result = None
            room.round_phase = "answering"
            room.round_complete = asyncio.Event()
            room.round_timer_started = asyncio.Event()
            room.round_ends_at = None

            await broadcast(
                room,
                "new_round",
                {
                    "round": room.current_round,
                    "rounds_to_play": room.rounds_to_play,
                    "letter": room.current_letter,
                    "categories": room.categories,
                    "round_ends_at": None,
                    "players": [{"id": p.id, "name": p.name} for p in room.players],
                    "scores": {
                        p.name: room.scores.get(p.id, 0) for p in room.players
                    },
                },
            )

            await room.round_timer_started.wait()

            # Basta was called: everyone else has until the countdown ends.
            if room.round_ends_at:
                round_ends_at = datetime.fromisoformat(room.round_ends_at)
                remaining = (round_ends_at - datetime.now(timezone.utc)).total_seconds()
                await wait_event(room.round_complete, remaining)

            flush_missing_drafts(room)

            room.round_ends_at = None
            room.round_complete = None
            room.round_timer_started = None

            room.round_phase = "review"
            for category_index in range(len(room.categories)):
                room.review_category_index = category_index
                room.review_advance = asyncio.Event() if room.host_paced else None
                await broadcast(room, "review_category", _review_payload(room))
                if room.review_advance:
                    await wait_event(room.review_advance, HOST_PACED_TIMEOUT_SECONDS)
                else:
                    await asyncio.sleep(REVIEW_SECONDS)
            room.review_category_index = None
            room.review_advance = None

            room.round_phase = "reveal"

            player_ids = [p.id for p in room.players]
            result = score_round(
                room.current_answers,
                player_ids,
                room.categories,
                room.current_letter or "",
                vetoed_answers(room),
            )

            for pid, delta in result.points.items():
                room.scores[pid] = room.scores.get(pid, 0) + delta

            if room.current_round >= room.rounds_to_play:
                best_score = max(room.scores.values()) if room.scores else 0
                for player in room.players:
                    if room.scores.get(player.id, 0) == best_score:
                        room.winner = player.id
                        break

            room.last_round_result = serialize_round_result(room, result)

            await broadcast(room, "round_result", room.last_round_result)

            if room.current_round >= room.rounds_to_play:
                await asyncio.sleep(REVEAL_SECONDS)
                room.phase = GamePhase.FINISHED
                room.round_phase = None
                await broadcast(
                    room,
                    "game_over",
                    {
                        "winner": room.winner,
                        "winner_name": winner_name(room),
                        "scores": room.last_round_result["scores"],
                    },
                )
                return

            if room.host_paced:
                room.next_round = asyncio.Event()
                await wait_event(room.next_round, HOST_PACED_TIMEOUT_SECONDS)
                room.next_round = None
            else:
                await asyncio.sleep(REVEAL_SECONDS)

    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception("Basta game loop crashed for room %s", room.code)
        room.phase = GamePhase.FINISHED
        room.round_phase = None
