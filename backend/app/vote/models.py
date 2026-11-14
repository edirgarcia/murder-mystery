"""Vote specific Pydantic models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .config import MAX_RATING, MIN_RATING


class StartVTRequest(BaseModel):
    item_count: Literal[10, 15, 20] = 15


class RateRequest(BaseModel):
    item: int = Field(ge=1)
    rating: int = Field(ge=MIN_RATING, le=MAX_RATING)
