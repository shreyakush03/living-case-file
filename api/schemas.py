"""What the API accepts. Anything else is refused before it reaches the engine."""
from __future__ import annotations

from typing import Literal

from evals.research_benchmark import QUESTIONS
from pydantic import BaseModel, ConfigDict, Field, model_validator

Strategy = Literal["retrieve_verify", "plan_execute", "react", "challenger"]
Way = Literal["auto", "retrieve_verify", "plan_execute", "react", "challenger"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Budget(Strict):
    model_calls: int = Field(30, ge=1, le=60)
    searches: int = Field(20, ge=1, le=40)
    rounds: int = Field(2, ge=0, le=3)


class Start(Strict):
    actor_id: str = Field(min_length=1, max_length=60)
    strategy: Way = "auto"  # the investigator decides for itself
    profile: Literal["plain", "metadata"] = "plain"
    question_id: str | None = Field(None, max_length=20)
    question: str | None = Field(None, min_length=10, max_length=4000)
    budget: Budget = Budget()
    human_review: bool = False
    remember: bool = False  # start from the lasting matter file and save the findings to it
    request_key: str | None = Field(None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def one_question(self):
        if bool(self.question_id) == bool(self.question):
            raise ValueError("Give exactly one of question_id and question")
        return self


class NewDocument(Strict):
    document_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,59}$")
    text: str = Field(min_length=20, max_length=50_000)
    kind: Literal["document", "transcript", "court_notice", "court_order", "client_message",
                  "client_email"] | None = None
    visibility: Literal["matter_shared", "team_internal", "lawyer_private"] = "matter_shared"


class Evidence(Strict):
    actor_id: str = Field(min_length=1, max_length=60)
    story_documents: list[str] = Field([], max_length=5)  # from the supplied bundle, ID:version
    documents: list[NewDocument] = Field([], max_length=5)
    question_id: str | None = Field(None, max_length=20)  # what to ask when rechecking
    human_review: bool = True

    @model_validator(mode="after")
    def something(self):
        if not self.story_documents and not self.documents:
            raise ValueError("Give at least one document")
        return self


class Citation(Strict):
    actor_id: str = Field(min_length=1, max_length=60)
    claim: str = Field(min_length=10, max_length=1000)
    document_id: str = Field(min_length=3, max_length=80)
    source_version: str | None = Field(None, max_length=40)
    quote: str = Field(min_length=10, max_length=3000)
    kind: Literal["court_holding", "contrary_authority", "party_assertion", "record_fact"] = "court_holding"
    request_key: str | None = Field(None, min_length=1, max_length=100)


class ReviewLink(Strict):
    url: str = Field(max_length=500)


class BenchmarkRun(Strict):
    strategy: Strategy
    question_id: Literal[QUESTIONS]
    profile: Literal["plain", "metadata"]
    again: bool = False


class WorkflowTime(Strict):
    seconds: float = Field(ge=0, le=86400)


class Stop(Strict):
    actor_id: str = Field(min_length=1, max_length=60)


class Resume(Strict):
    actor_id: str = Field(min_length=1, max_length=60)
    answer: str | None = Field(None, min_length=1, max_length=2000)
