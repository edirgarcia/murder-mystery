"""Basta specific Pydantic models."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from .config import ROUND_SECONDS, ROUNDS_TO_PLAY


class StartBastaRequest(BaseModel):
    categories: list[str] | None = None
    rounds_to_play: int = Field(default=ROUNDS_TO_PLAY, ge=1, le=20)
    round_seconds: int = Field(default=ROUND_SECONDS, ge=5, le=300)
    host_paced: bool = False

    @field_validator("categories")
    @classmethod
    def validate_categories(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None

        cleaned: list[str] = []
        seen: set[str] = set()
        for category in value:
            name = category.strip()
            key = name.casefold()
            if name and key not in seen:
                cleaned.append(name[:40])
                seen.add(key)

        if not cleaned:
            raise ValueError("At least one category is required")
        if len(cleaned) > 12:
            raise ValueError("Basta supports up to 12 categories")
        return cleaned


class SubmitAnswersRequest(BaseModel):
    answers: dict[str, str]
    auto_submit: bool = False


class VetoRequest(BaseModel):
    category: str
    target_player_id: str
