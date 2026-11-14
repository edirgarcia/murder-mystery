"""Pure functions for Candy Tasting results."""

from __future__ import annotations

from .config import MAX_RATING, MIN_RATING

# ratings: {player_id: {candy_number: rating}}
Ratings = dict[str, dict[int, int]]


def candy_averages(ratings: Ratings, candy_count: int) -> list[dict]:
    """Average rating per candy, in candy order. average is None if nobody rated it."""
    rows = []
    for candy in range(1, candy_count + 1):
        values = [r[candy] for r in ratings.values() if candy in r]
        rows.append(
            {
                "candy": candy,
                "average": round(sum(values) / len(values), 2) if values else None,
                "count": len(values),
            }
        )
    return rows


def taste_distance(a: dict[int, int], b: dict[int, int]) -> tuple[float, int] | None:
    """Mean absolute rating difference over candies both players rated."""
    shared = a.keys() & b.keys()
    if not shared:
        return None
    total = sum(abs(a[c] - b[c]) for c in shared)
    return total / len(shared), len(shared)


def closest_matches(ratings: Ratings, names: dict[str, str]) -> dict[str, dict | None]:
    """For each player, the other player with the most similar ratings.

    Smaller mean absolute difference wins; ties go to the pair with more
    candies in common, then to the name alphabetically (deterministic).
    """
    span = MAX_RATING - MIN_RATING
    result: dict[str, dict | None] = {}
    for pid in names:
        best: tuple[tuple[float, int, str], dict] | None = None
        for other in names:
            if other == pid:
                continue
            dist = taste_distance(ratings.get(pid, {}), ratings.get(other, {}))
            if dist is None:
                continue
            mad, shared = dist
            key = (mad, -shared, names[other].lower())
            if best is None or key < best[0]:
                best = (
                    key,
                    {
                        "player_id": other,
                        "player_name": names[other],
                        "similarity": round(100 * (1 - mad / span)),
                        "shared": shared,
                    },
                )
        result[pid] = best[1] if best else None
    return result


def player_moods(ratings: Ratings, names: dict[str, str]) -> dict:
    """Most positive / most negative rater, by mean rating given.

    Players who rated nothing are ignored. Ties include every tied player.
    If everyone's mean is identical (or only one player rated) nobody wins
    either title.
    """
    means = {
        pid: sum(r.values()) / len(r)
        for pid, r in ratings.items()
        if pid in names and r
    }
    out: dict = {
        "averages": {pid: round(m, 2) for pid, m in means.items()},
        "positive": None,
        "negative": None,
    }
    if len(means) < 2:
        return out
    hi, lo = max(means.values()), min(means.values())
    if hi == lo:
        return out

    def pick(target: float) -> dict:
        return {
            "player_names": sorted((names[p] for p, m in means.items() if m == target), key=str.lower),
            "average": round(target, 2),
        }

    out["positive"] = pick(hi)
    out["negative"] = pick(lo)
    return out


def build_results(ratings: Ratings, names: dict[str, str], candy_count: int) -> dict:
    return {
        "candy_count": candy_count,
        "averages": candy_averages(ratings, candy_count),
        "matches": closest_matches(ratings, names),
        "moods": player_moods(ratings, names),
    }
