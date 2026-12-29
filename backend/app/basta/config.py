"""Basta game settings."""

from __future__ import annotations

SLUG = "basta"
API_PREFIX = "/api/ba/games"

MIN_PLAYERS = 2
MAX_PLAYERS = 20
ROUND_SECONDS = 15
REVIEW_SECONDS = 10
VETOES_REQUIRED = 2
REVEAL_SECONDS = 20
ROUNDS_TO_PLAY = 6

DEFAULT_CATEGORIES = [
    "Nombre",
    "Apellido",
    "Ciudad o pais",
    "Animal",
    "Comida",
    "Color",
    "Cosa",
    "Planta",
]

# Rare/hard letters in Spanish (K, Q, W, X, Y, Z) are excluded.
DEFAULT_LETTERS = list("ABCDEFGHIJLMNOPRSTUV")
