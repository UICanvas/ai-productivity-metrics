from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


def hours_between(a: datetime | None, b: datetime | None) -> float | None:
    """Elapsed hours from a to b; None if either is missing or time runs backwards."""
    if a is None or b is None or b < a:
        return None
    return (b - a).total_seconds() / 3600.0


@dataclass
class PullRequest:
    id: int
    author: str
    title: str
    created_at: datetime
    merged_at: datetime | None = None
    first_review_at: datetime | None = None
    first_commit_at: datetime | None = None
    additions: int = 0
    deletions: int = 0
    changed_files: int = 0
    review_rounds: int = 0  # number of CHANGES_REQUESTED reviews
    labels: list[str] = field(default_factory=list)
    ai_assisted: bool = False
    is_revert: bool = False

    @property
    def merged(self) -> bool:
        return self.merged_at is not None

    @property
    def size(self) -> int:
        return self.additions + self.deletions

    @property
    def cycle_time_h(self) -> float | None:
        """Opened -> merged."""
        return hours_between(self.created_at, self.merged_at)

    @property
    def first_review_h(self) -> float | None:
        """Opened -> first review."""
        return hours_between(self.created_at, self.first_review_at)

    @property
    def lead_time_h(self) -> float | None:
        """First commit -> merged."""
        return hours_between(self.first_commit_at, self.merged_at)


@dataclass
class Commit:
    sha: str
    author: str
    date: datetime
    additions: int
    deletions: int
    ai_assisted: bool
