"""Mario Kart Awards settings."""

from __future__ import annotations

SLUG = "awards"
API_PREFIX = "/api/aw/games"

MIN_PLAYERS = 2
MAX_PLAYERS = 15

# (id, label, emoji, description) in display order
CATEGORIES: tuple[tuple[str, str, str, str], ...] = (
    ("stylish", "Drip Kart", "🏎️", "Best-looking character, kart, wheels and glider combo."),
    ("crashout", "Funniest Crashout", "💥", "Most entertaining wipeout, meltdown or rage moment."),
    ("blue_shell", "Shell Magnet", "🐢", "Always gets hit by shells, no matter what they do."),
    ("chaos", "Chaos Agent", "🍌", "Causes the most mayhem with items and wild moves."),
    ("champion", "People's Champion", "❤️", "The player everyone is rooting for."),
)
CATEGORY_IDS = tuple(c[0] for c in CATEGORIES)
