"""Synthetic PR generator for demos and tests.

IMPORTANT: the AI-vs-other effects below are *baked into the generator* so the
dashboard has something to show. They are not findings about real teams."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from .model import PullRequest

START = datetime(2026, 1, 5, tzinfo=timezone.utc)  # a Monday
AUTHORS = [f"dev-{i:02d}" for i in range(1, 9)]


def generate_sample(seed: int = 42, weeks: int = 26) -> list[PullRequest]:
    rng = random.Random(seed)
    prs: list[PullRequest] = []
    pid = 1000
    for w in range(weeks):
        adoption = min(0.65, 0.05 + 0.03 * w)  # AI use ramps up over time
        for _ in range(rng.randint(9, 16)):
            pid += 1
            ai = rng.random() < adoption
            size = max(3, int(rng.lognormvariate(4.6, 0.9) * (1.25 if ai else 1.0)))
            adds = int(size * rng.uniform(0.55, 0.85))
            created = START + timedelta(weeks=w, days=rng.randint(0, 4), hours=rng.uniform(8, 17))
            cycle = rng.lognormvariate(2.6, 0.7) * (size / 120) ** 0.35 * (0.8 if ai else 1.0)
            review_delay = min(rng.lognormvariate(1.5, 0.8) * (0.85 if ai else 1.0), cycle * 0.8)
            merged = rng.random() > 0.08
            revert = merged and rng.random() < (0.05 if ai else 0.03)
            prs.append(PullRequest(
                id=pid, author=rng.choice(AUTHORS),
                title=("Revert: " if revert else "") + f"Change {pid}",
                created_at=created,
                merged_at=created + timedelta(hours=cycle) if merged else None,
                first_review_at=created + timedelta(hours=review_delay),
                first_commit_at=created - timedelta(hours=rng.uniform(2, 30)),
                additions=adds, deletions=size - adds,
                changed_files=max(1, size // 40),
                review_rounds=min(4, int(rng.expovariate(1 / (0.9 if ai else 0.7)))),
                labels=(["ai-assisted"] if ai else []) + [rng.choice(["feature", "bug", "chore"])],
                ai_assisted=ai, is_revert=revert,
            ))
    return prs
