"""Pure functions for Mario Kart Awards results."""

from __future__ import annotations

from .config import CATEGORIES

# ballots: {voter_id: {category_id: voted_number}}
Ballots = dict[str, dict[str, int]]


def build_results(ballots: Ballots) -> list[dict]:
    """Per category: vote tally and the winner(s). Ties include every tied number."""
    results = []
    for cat_id, label, emoji, description in CATEGORIES:
        tally: dict[int, int] = {}
        for ballot in ballots.values():
            if cat_id in ballot:
                tally[ballot[cat_id]] = tally.get(ballot[cat_id], 0) + 1
        top = max(tally.values()) if tally else 0
        results.append(
            {
                "id": cat_id,
                "label": label,
                "emoji": emoji,
                "description": description,
                "winners": sorted(n for n, c in tally.items() if c == top) if tally else [],
                "votes": top,
                "total_votes": sum(tally.values()),
                "tally": [
                    {"number": n, "votes": c}
                    for n, c in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))
                ],
            }
        )
    return results
