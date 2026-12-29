"""Funny questions specific Pydantic models."""

from __future__ import annotations

from pydantic import BaseModel, Field



class StartFQRequest(BaseModel):
    categories: list[str] | None = None
    max_spice: int = Field(default=2, ge=1, le=4)
    points_to_win: int = Field(default=20, ge=5, le=50)
    host_paced: bool = False


class VoteRequest(BaseModel):
    voted_for: str  # player_id


class PlayerScoreEntry(BaseModel):
    player_id: str
    player_name: str
    score: int
    has_shame: bool
