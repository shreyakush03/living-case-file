"""What the API accepts. Anything else is refused before it reaches the engine."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Strategy = Literal["retrieve_verify", "plan_execute", "react", "challenger"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Budget(Strict):
    model_calls: int = Field(30, ge=1, le=60)
    searches: int = Field(20, ge=1, le=40)
    rounds: int = Field(2, ge=0, le=3)


class Start(Strict):
    actor_id: str = Field(min_length=1, max_length=60)
    strategy: Strategy = "challenger"
    profile: Literal["plain", "metadata"] = "plain"
    question_id: str | None = Field(None, max_length=20)
    question: str | None = Field(None, min_length=10, max_length=4000)
    budget: Budget = Budget()
    human_review: bool = False
    request_key: str | None = Field(None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def one_question(self):
        if bool(self.question_id) == bool(self.question):
            raise ValueError("Give exactly one of question_id and question")
        return self


class BenchmarkRun(Strict):
    strategy: Strategy
    question_id: Literal["R01", "R02"]
    profile: Literal["plain", "metadata"]
    again: bool = False


class WorkflowTime(Strict):
    seconds: float = Field(ge=0, le=86400)


class Resume(Strict):
    actor_id: str = Field(min_length=1, max_length=60)
    answer: str | None = Field(None, min_length=1, max_length=2000)
