"""Thin GitHub REST client. NOT covered by the offline test suite (needs network
and a token); the pure mapping logic it relies on, `parse_github_pr`, is tested.
Each PR costs 3 extra API calls (details, reviews, commits): mind rate limits."""
from __future__ import annotations

import json
import urllib.request

from .ingest import AIConfig, parse_github_pr
from .model import PullRequest

API = "https://api.github.com"


def _get(url: str, token: str | None):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "aimetrics"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_prs(repo: str, token: str | None = None, max_prs: int = 100, cfg: AIConfig | None = None) -> list[PullRequest]:
    out: list[PullRequest] = []
    page = 1
    while len(out) < max_prs:
        batch = _get(f"{API}/repos/{repo}/pulls?state=closed&per_page=50&page={page}", token)
        if not batch:
            break
        for item in batch:
            if len(out) >= max_prs:
                break
            n = item["number"]
            detail = _get(f"{API}/repos/{repo}/pulls/{n}", token)
            reviews = _get(f"{API}/repos/{repo}/pulls/{n}/reviews?per_page=100", token)
            commits = _get(f"{API}/repos/{repo}/pulls/{n}/commits?per_page=100", token)
            out.append(parse_github_pr(detail, reviews, commits, cfg))
        page += 1
    return out
