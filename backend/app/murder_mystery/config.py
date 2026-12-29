"""Murder mystery game settings."""

from __future__ import annotations

SLUG = "murder-mystery"
API_PREFIX = "/api/mm/games"

MIN_PLAYERS = 4
MAX_PLAYERS = 12

# When True, always generate puzzles live instead of loading pre-generated ones.
LIVE_GENERATE = False
