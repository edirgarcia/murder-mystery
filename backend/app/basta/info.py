"""Basta game info builder for the shared lobby router."""

from __future__ import annotations

from ..shared.info import base_game_info
from .config import MAX_PLAYERS, MIN_PLAYERS, REVIEW_SECONDS, VETOES_REQUIRED
from .game_state import BastaRoom
from .rounds import review_answers


def build_game_info(room: BastaRoom) -> dict:
    """Build the game info response dict for Basta."""
    id_to_name = {p.id: p.name for p in room.players}
    name_scores = {
        id_to_name.get(pid, pid): score for pid, score in room.scores.items()
    }

    winner_name = id_to_name.get(room.winner, None) if room.winner else None
    current_review_category = None
    current_review_index = None
    current_review_answers = []
    if room.review_category_index is not None:
        current_review_index = room.review_category_index
        current_review_category = room.categories[room.review_category_index]
        current_review_answers = review_answers(room, current_review_category)

    return {
        **base_game_info(room, MIN_PLAYERS, MAX_PLAYERS),
        "scores": name_scores,
        "current_round": room.current_round,
        "round_phase": room.round_phase,
        "categories": room.categories,
        "current_letter": room.current_letter,
        "current_review_category": current_review_category,
        "current_review_index": current_review_index,
        "current_review_answers": current_review_answers,
        "review_seconds": REVIEW_SECONDS,
        "vetoes_required": VETOES_REQUIRED,
        "round_ends_at": room.round_ends_at,
        "submissions_in": len(room.current_answers),
        "winner": winner_name,
        "rounds_to_play": room.rounds_to_play,
        "round_seconds": room.round_seconds,
        "host_paced": room.host_paced,
        "last_round_result": room.last_round_result,
    }
