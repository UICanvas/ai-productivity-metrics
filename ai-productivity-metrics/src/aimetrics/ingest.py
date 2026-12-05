from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .model import Commit, PullRequest


@dataclass
class AIConfig:
    """How to decide a change was AI-assisted. All matching is case-insensitive.
    This is self-reported signal (labels, trailers), not detection."""

    labels: set[str] = field(default_factory=lambda: {"ai-assisted", "ai-generated", "copilot", "claude"})
    body_markers: tuple[str, ...] = ("[ai-assisted]", "ai-assisted: yes")
    trailer_markers: tuple[str, ...] = (
        "co-authored-by: claude",
        "co-authored-by: github copilot",
        "co-authored-by: copilot",
        "ai-assisted: yes",
    )

    def is_ai(self, labels: list[str], body: str = "", messages: list[str] | None = None) -> bool:
        if any(label.lower() in self.labels for label in labels):
            return True
        if any(m in (body or "").lower() for m in self.body_markers):
            return True
        text = "\n".join(messages or []).lower()
        return any(m in text for m in self.trailer_markers)


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def pr_to_dict(pr: PullRequest) -> dict:
    return {
        "id": pr.id, "author": pr.author, "title": pr.title,
        "created_at": _iso(pr.created_at), "merged_at": _iso(pr.merged_at),
        "first_review_at": _iso(pr.first_review_at), "first_commit_at": _iso(pr.first_commit_at),
        "additions": pr.additions, "deletions": pr.deletions, "changed_files": pr.changed_files,
        "review_rounds": pr.review_rounds, "labels": pr.labels,
        "ai_assisted": pr.ai_assisted, "is_revert": pr.is_revert,
    }


def pr_from_dict(d: dict) -> PullRequest:
    return PullRequest(
        id=int(d["id"]), author=d.get("author", "unknown"), title=d.get("title", ""),
        created_at=parse_dt(d["created_at"]), merged_at=parse_dt(d.get("merged_at")),
        first_review_at=parse_dt(d.get("first_review_at")), first_commit_at=parse_dt(d.get("first_commit_at")),
        additions=int(d.get("additions", 0)), deletions=int(d.get("deletions", 0)),
        changed_files=int(d.get("changed_files", 0)), review_rounds=int(d.get("review_rounds", 0)),
        labels=list(d.get("labels", [])), ai_assisted=bool(d.get("ai_assisted", False)),
        is_revert=bool(d.get("is_revert", False)),
    )


def save_prs(prs: list[PullRequest], path: str | Path) -> None:
    Path(path).write_text(json.dumps([pr_to_dict(p) for p in prs], indent=2), encoding="utf-8")


def load_prs(path: str | Path) -> list[PullRequest]:
    return [pr_from_dict(d) for d in json.loads(Path(path).read_text(encoding="utf-8"))]


def parse_github_pr(pr: dict, reviews: list[dict] | None = None, commits: list[dict] | None = None,
                    cfg: AIConfig | None = None) -> PullRequest:
    """Map GitHub REST API objects (pull, its reviews, its commits) to a PullRequest."""
    cfg = cfg or AIConfig()
    reviews = reviews or []
    commits = commits or []
    author = (pr.get("user") or {}).get("login", "unknown")
    labels = [lb["name"] for lb in pr.get("labels", [])]
    review_times = [
        dt
        for r in reviews
        if (r.get("user") or {}).get("login") != author
        and (dt := parse_dt(r.get("submitted_at"))) is not None
    ]
    commit_times = []
    messages = []
    for c in commits:
        commit = c.get("commit") or {}
        author_info = commit.get("author") or commit.get("committer") or {}
        dt = parse_dt(author_info.get("date"))
        if dt is not None:
            commit_times.append(dt)
        messages.append(commit.get("message", "") if isinstance(commit, dict) else "")
    title = pr.get("title", "")
    return PullRequest(
        id=pr["number"], author=author, title=title,
        created_at=parse_dt(pr["created_at"]), merged_at=parse_dt(pr.get("merged_at")),
        first_review_at=min(review_times) if review_times else None,
        first_commit_at=min(commit_times) if commit_times else None,
        additions=pr.get("additions", 0), deletions=pr.get("deletions", 0),
        changed_files=pr.get("changed_files", 0),
        review_rounds=sum(1 for r in reviews if r.get("state") == "CHANGES_REQUESTED"),
        labels=labels, ai_assisted=cfg.is_ai(labels, pr.get("body") or "", messages),
        is_revert=title.lower().startswith("revert"),
    )


def commits_from_git(repo: str | Path, since: str | None = None, cfg: AIConfig | None = None) -> list[Commit]:
    """Read commits (with line stats) from a local repository."""
    cfg = cfg or AIConfig()
    cmd = ["git", "-C", str(repo), "log", "--numstat", "--format=%x1d%H%x1f%aI%x1f%an%x1f%B%x1e"]
    if since:
        cmd.append(f"--since={since}")
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    commits: list[Commit] = []
    for chunk in out.split("\x1d")[1:]:
        head, _, stats = chunk.partition("\x1e")
        sha, date, author, body = head.split("\x1f", 3)
        add = dele = 0
        for line in stats.strip().splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                add += int(parts[0]) if parts[0].isdigit() else 0
                dele += int(parts[1]) if parts[1].isdigit() else 0
        commits.append(Commit(sha, author, parse_dt(date), add, dele, cfg.is_ai([], "", [body])))
    return commits
