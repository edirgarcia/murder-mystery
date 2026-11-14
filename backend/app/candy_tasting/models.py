"""Candy Tasting specific Pydantic models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .config import MAX_RATING, MIN_RATING


class StartCTRequest(BaseModel):
    candy_count: Literal[12, 15, 20] = 15


class RateRequest(BaseModel):
    candy: int = Field(ge=1)
    rating: int = Field(ge=MIN_RATING, le=MAX_RATING)
