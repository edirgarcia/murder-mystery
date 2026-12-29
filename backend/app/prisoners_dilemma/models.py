"""Prisoner's Dilemma specific Pydantic models."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, model_validator



class TeamColor(str, Enum):
    RED = "red"
    BLUE = "blue"


class Decision(str, Enum):
    TRUST = "trust"
    BETRAY = "betray"


class StartPDRequest(BaseModel):
    voting_seconds: int = Field(default=45, ge=15, le=180)
    accusation_seconds: int = Field(default=20, ge=10, le=90)


class VoteRequest(BaseModel):
    choice: Decision
    sabotage: bool = False


class AccusationRequest(BaseModel):
    accuse: bool = False
    target_id: str | None = None

    @model_validator(mode="after")
    def validate_target(self) -> "AccusationRequest":
        if self.accuse and not self.target_id:
            raise ValueError("target_id is required when accuse is true")
        if not self.accuse:
            self.target_id = None
        return self


class PDPrivateState(BaseModel):
    player_id: str
    player_name: str
    team: TeamColor
    is_spy: bool
    spy_active: bool
    sabotage_charges: int
