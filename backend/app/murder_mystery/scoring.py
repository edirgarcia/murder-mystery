"""Murder mystery scoring: the leaderboard and the traitor-mode verdict."""

from __future__ import annotations

from .game_state import MurderRoom
from .models import LeaderboardEntry


def traitor_outcome(room: MurderRoom) -> tuple[bool, int, int]:
    """Return (murderer_caught, detectives_correct, detectives_total).

    The murderer is "caught" only if a strict majority of detectives correctly
    accuse them -- so the murderer just needs to keep correct guesses under half.
    """
    detectives = [p for p in room.players if p.id != room.murderer_player_id]
    total = len(detectives)
    correct = sum(
        1
        for p in detectives
        if (g := room.guesses.get(p.id)) and g.suspect_name == room.murderer_name
    )
    caught = correct * 2 > total
    return caught, correct, total


def build_leaderboard(room: MurderRoom) -> list[LeaderboardEntry]:
    """Build a sorted leaderboard: correct+fastest first, then incorrect, then no-guess.

    In traitor mode the murderer doesn't guess and is omitted from the board.
    """
    entries: list[LeaderboardEntry] = []

    for player in room.players:
        if room.traitor_mode and player.id == room.murderer_player_id:
            continue
        guess = room.guesses.get(player.id)
        if guess:
            time_taken = None
            if room.started_at:
                time_taken = (guess.guessed_at - room.started_at).total_seconds()
            entries.append(LeaderboardEntry(
                rank=0,
                player_name=player.name,
                suspect_guessed=guess.suspect_name,
                correct=guess.suspect_name == room.murderer_name,
                time_taken_seconds=time_taken,
            ))
        else:
            entries.append(LeaderboardEntry(
                rank=0,
                player_name=player.name,
                suspect_guessed="—",
                correct=False,
                time_taken_seconds=None,
            ))

    def sort_key(e: LeaderboardEntry):
        if e.correct:
            return (0, e.time_taken_seconds or 0)
        if e.time_taken_seconds is not None:
            return (1, e.time_taken_seconds)
        return (2, 0)

    entries.sort(key=sort_key)
    for i, e in enumerate(entries):
        e.rank = i + 1

    return entries
