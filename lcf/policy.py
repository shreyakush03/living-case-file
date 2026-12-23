"""Who may read what, and which source may replace which.

These checks are plain code. Nothing a model or a document says can change them.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

ALL_VISIBILITY = ("matter_shared", "team_internal", "lawyer_private")

# Higher rank wins. Unknown kinds rank lowest.
AUTHORITY = {
    "court_order": 3,
    "court_notice": 3,
    "legal_source": 2,
    "document": 1,
    "transcript": 1,
    "client_email": 0,
    "client_message": 0,
}


@dataclass(frozen=True)
class Actor:
    actor_id: str
    org: str
    allowed_matters: tuple[str, ...]
    allowed_visibility: tuple[str, ...] = ALL_VISIBILITY
    can_approve: bool = False
    can_execute: bool = False

    def can_read(self, record: dict) -> bool:
        """Both the matter and the visibility must be allowed."""
        return (
            record["org"] == self.org
            and record["matter"] in self.allowed_matters
            and record["visibility"] in self.allowed_visibility
        )

    def can_see_actions(self, org: str, matter: str) -> bool:
        """Approvals, proposals and the action ledger are the firm's internal records."""
        return self.can_read({"org": org, "matter": matter, "visibility": "team_internal"})

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Actor":
        return cls(
            actor_id=data["actor_id"],
            org=data["org"],
            allowed_matters=tuple(data["allowed_matters"]),
            allowed_visibility=tuple(data["allowed_visibility"]),
            can_approve=data["can_approve"],
            can_execute=data["can_execute"],
        )


def held_back(record: dict) -> bool:
    """A lawyer's private note. It reaches the model only when asked for by name.

    Something a lawyer said in an earlier session is private too, but is ordinary
    memory for that lawyer, so it is not held back.
    """
    return record["visibility"] == "lawyer_private" and "session" not in str(record["sources"])


def authority(kind: str | None) -> int:
    return AUTHORITY.get(kind or "", 0)
