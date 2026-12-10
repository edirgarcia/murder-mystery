"""Mario Kart Awards Pydantic models."""

from __future__ import annotations

from pydantic import BaseModel


class BallotRequest(BaseModel):
    # {category_id: player number}; omitted or null means "left blank"
    votes: dict[str, int | None]
