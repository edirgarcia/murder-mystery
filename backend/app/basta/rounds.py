"""Round bookkeeping on a BastaRoom: drafts, vetoes, and the payloads built from them.

Pure scoring rules live in ``scoring.py``; this module reads and updates room state.
"""

from __future__ import annotations

from .config import VETOES_REQUIRED
from .game_state import BastaRoom
from .scoring import RoundScore, normalize_text

MAX_ANSWER_LENGTH = 80


def clean_answers(room: BastaRoom, answers: dict[str, str]) -> dict[str, str]:
    """Keep one trimmed, length-capped answer per category of this room."""
    return {
        category: answers.get(category, "").strip()[:MAX_ANSWER_LENGTH]
        for category in room.categories
    }


def flush_missing_drafts(room: BastaRoom) -> None:
    """When time runs out, a player's saved draft becomes their answers."""
    for player in room.players:
        if player.id not in room.current_answers:
            draft = room.current_drafts.get(player.id, {})
            room.current_answers[player.id] = clean_answers(room, draft)


def word_veto_counts(room: BastaRoom, category: str) -> dict[str, int]:
    """Vetoes per normalized word: a veto against one player's answer counts
    against everyone who wrote the same word."""
    word_voters: dict[str, set[str]] = {}
    for target_pid, voter_ids in room.current_vetoes.get(category, {}).items():
        answer = room.current_answers.get(target_pid, {}).get(category, "")
        normalized_answer = normalize_text(answer)
        if normalized_answer:
            word_voters.setdefault(normalized_answer, set()).update(voter_ids)
    return {word: len(voters) for word, voters in word_voters.items()}


def vetoed_answers(room: BastaRoom) -> dict[str, set[str]]:
    """{category: player ids whose answer collected enough vetoes to be struck}."""
    vetoed: dict[str, set[str]] = {}
    for category in room.current_vetoes:
        vetoed_words = {
            word
            for word, veto_count in word_veto_counts(room, category).items()
            if veto_count >= VETOES_REQUIRED
        }
        if not vetoed_words:
            continue

        for player in room.players:
            answer = room.current_answers.get(player.id, {}).get(category, "")
            if normalize_text(answer) in vetoed_words:
                vetoed.setdefault(category, set()).add(player.id)
    return vetoed


def players_with_answer(room: BastaRoom, category: str, answer: str) -> list[str]:
    """Ids of every player who gave this same (normalized) answer."""
    normalized_answer = normalize_text(answer)
    return [
        player.id
        for player in room.players
        if normalize_text(room.current_answers.get(player.id, {}).get(category, ""))
        == normalized_answer
    ]


def review_answers(room: BastaRoom, category: str) -> list[dict]:
    """Every player's answer for a category, with its current veto count."""
    veto_counts = word_veto_counts(room, category)
    answers = []
    for player in room.players:
        answer = room.current_answers.get(player.id, {}).get(category, "")
        answers.append({
            "player_id": player.id,
            "player_name": player.name,
            "answer": answer,
            "veto_count": veto_counts.get(normalize_text(answer), 0),
        })
    return answers


def winner_name(room: BastaRoom) -> str | None:
    """Name(s) of the top scorer(s), joined with " / " on a tie."""
    if not room.scores:
        return None

    best_score = max(room.scores.values())
    winners = [
        player.name
        for player in room.players
        if room.scores.get(player.id, 0) == best_score
    ]
    if not winners:
        return None
    return " / ".join(winners)


def serialize_round_result(room: BastaRoom, result: RoundScore) -> dict:
    """The ``round_result`` payload, keyed by player name for display."""
    id_to_name = {p.id: p.name for p in room.players}

    def named(pid: str) -> str:
        return id_to_name.get(pid, pid)

    category_results = [
        {
            "category": category_result.category,
            "answers": {named(pid): answer for pid, answer in category_result.answers.items()},
            "points": {named(pid): points for pid, points in category_result.points.items()},
            "invalid_players": [named(pid) for pid in category_result.invalid_players],
            "vetoed_players": [named(pid) for pid in category_result.vetoed_players],
        }
        for category_result in result.category_results
    ]

    return {
        "letter": room.current_letter,
        "categories": room.categories,
        "category_results": category_results,
        "round_points": {named(pid): points for pid, points in result.points.items()},
        "scores": {named(pid): score for pid, score in room.scores.items()},
        "winner_name": winner_name(room) if room.current_round >= room.rounds_to_play else None,
    }
