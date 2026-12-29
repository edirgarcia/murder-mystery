"""Prisoner's Dilemma game settings."""

from __future__ import annotations

SLUG = "prisoners-dilemma"
API_PREFIX = "/api/pd/games"

MIN_PLAYERS = 4
MAX_PLAYERS = 16
TOTAL_ROUNDS = 10
SPY_SABOTAGE_CHARGES = 3
VOTE_SECONDS = 45
ACCUSATION_SECONDS = 20
REVEAL_SECONDS = 25
