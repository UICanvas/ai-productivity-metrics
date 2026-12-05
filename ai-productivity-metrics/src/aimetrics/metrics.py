from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from statistics import median as _median

from .model import PullRequest

METRICS: dict[str, tuple[str, Callable[[PullRequest], float | None]]] = {
    "cycle_time_h": ("Cycle time (open to merge)", lambda p: p.cycle_time_h),
    "first_review_h": ("Time to first review", lambda p: p.first_review_h),
    "lead_time_h": ("Lead time (first commit to merge)", lambda p: p.lead_time_h),
    "size": ("PR size (lines changed)", lambda p: float(p.size)),
    "review_rounds": ("Review rounds (changes requested)", lambda p: float(p.review_rounds)),
}


def median(values: list[float]) -> float | None:
    return _median(values) if values else None


def percentile(values: list[float], p: float) -> float | None:
    """Linear-interpolated percentile, p in [0, 100]."""
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())  # Monday


def size_bucket(pr: PullRequest) -> str:
    return "S" if pr.size <= 100 else "M" if pr.size <= 400 else "L"


def _values(prs: list[PullRequest], metric: str, merged_only: bool = True) -> list[float]:
    getter = METRICS[metric][1]
    pool = [p for p in prs if p.merged] if merged_only else prs
    return [v for v in (getter(p) for p in pool) if v is not None]


def summarize(prs: list[PullRequest]) -> dict:
    merged = [p for p in prs if p.merged]
    weeks = {week_start(p.merged_at.date()) for p in merged}
    span_weeks = ((max(weeks) - min(weeks)).days // 7 + 1) if weeks else 0
    return {
        "opened": len(prs),
        "merged": len(merged),
        "median_cycle_h": median(_values(prs, "cycle_time_h")),
        "p90_cycle_h": percentile(_values(prs, "cycle_time_h"), 90),
        "median_first_review_h": median(_values(prs, "first_review_h")),
        "median_size": median(_values(prs, "size")),
        "median_review_rounds": median(_values(prs, "review_rounds")),
        "revert_rate": (sum(p.is_revert for p in merged) / len(merged)) if merged else None,
        "throughput_per_week": (len(merged) / span_weeks) if span_weeks else None,
    }


def weekly(prs: list[PullRequest]) -> list[dict]:
    """Per-week throughput and median cycle time by cohort; empty weeks are kept."""
    merged = [p for p in prs if p.merged]
    if not merged:
        return []
    by_week: dict[date, list[PullRequest]] = defaultdict(list)
    for p in merged:
        by_week[week_start(p.merged_at.date())].append(p)
    first, last = min(by_week), max(by_week)
    out, w = [], first
    while w <= last:
        group = by_week.get(w, [])
        ai = [p for p in group if p.ai_assisted]
        other = [p for p in group if not p.ai_assisted]
        out.append({
            "week": w.isoformat(),
            "merged": len(group), "merged_ai": len(ai), "merged_other": len(other),
            "ai_share": (len(ai) / len(group)) if group else None,
            "median_cycle_all": median(_values(group, "cycle_time_h")),
            "median_cycle_ai": median(_values(ai, "cycle_time_h")),
            "median_cycle_other": median(_values(other, "cycle_time_h")),
        })
        w += timedelta(days=7)
    return out


def _average_ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1  # ties share the average rank
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def permutation_p(a: list[float], b: list[float], n_perm: int = 2000, seed: int = 7) -> float:
    """Two-sided permutation test on the rank sum (equivalent to Mann-Whitney U).

    Rank-based, so it copes with the skewed, heavy-tailed distributions typical of
    cycle times, and it keeps its power where a difference-in-medians statistic
    saturates (e.g. well-separated groups). Deterministic for a given seed."""
    pool = a + b
    ranks = _average_ranks(pool)
    na = len(a)
    expected = na * (len(pool) + 1) / 2
    observed = abs(sum(ranks[:na]) - expected)
    rng = random.Random(seed)
    extreme = 0
    for _ in range(n_perm):
        rng.shuffle(ranks)
        if abs(sum(ranks[:na]) - expected) >= observed - 1e-9:
            extreme += 1
    return (extreme + 1) / (n_perm + 1)


def compare_cohorts(prs: list[PullRequest], n_perm: int = 2000, seed: int = 7, min_n: int = 10) -> list[dict]:
    ai = [p for p in prs if p.ai_assisted]
    other = [p for p in prs if not p.ai_assisted]
    rows = []
    for key, (label, _) in METRICS.items():
        a, b = _values(ai, key), _values(other, key)
        enough = len(a) >= min_n and len(b) >= min_n
        ma, mb = median(a), median(b)
        rows.append({
            "metric": key, "label": label, "n_ai": len(a), "n_other": len(b),
            "median_ai": ma, "median_other": mb,
            "delta_pct": ((ma - mb) / mb * 100) if (ma is not None and mb) else None,
            "p_value": permutation_p(a, b, n_perm, seed) if enough else None,
            "enough_data": enough,
        })
    return rows


def stratified(prs: list[PullRequest], metric: str = "cycle_time_h", min_n: int = 5) -> list[dict]:
    """Compare cohorts within PR-size buckets, so AI-vs-other is not just small-vs-large."""
    rows = []
    for bucket in ("S", "M", "L"):
        group = [p for p in prs if size_bucket(p) == bucket]
        a = _values([p for p in group if p.ai_assisted], metric)
        b = _values([p for p in group if not p.ai_assisted], metric)
        ma, mb = median(a), median(b)
        rows.append({
            "bucket": bucket, "n_ai": len(a), "n_other": len(b), "median_ai": ma, "median_other": mb,
            "delta_pct": ((ma - mb) / mb * 100) if (ma is not None and mb) else None,
            "enough_data": len(a) >= min_n and len(b) >= min_n,
        })
    return rows


def caveats(prs: list[PullRequest], comparison: list[dict], strata: list[dict]) -> list[str]:
    out = []
    ai_n = sum(p.ai_assisted for p in prs)
    if prs and (ai_n == 0 or ai_n == len(prs)):
        out.append("Only one cohort is present, so no AI vs non-AI comparison is possible.")
    if any(not r["enough_data"] for r in comparison) and 0 < ai_n < len(prs):
        out.append("Some comparisons have fewer than 10 merged PRs in a cohort; their p-values are withheld.")
    if any(not s["enough_data"] for s in strata):
        out.append("Some size buckets have too few PRs in one cohort to compare reliably.")
    out += [
        "AI-assisted status is self-reported (labels, trailers, PR text); unlabelled AI use is counted as non-AI.",
        "Cohorts differ in more than AI use (task type, author experience, adoption timing). Treat differences as correlation, not causation.",
        "Times are wall-clock hours, including nights and weekends.",
        "These are team-level delivery signals. Do not use them to rank individuals.",
    ]
    return out


def build_report(prs: list[PullRequest], n_perm: int = 2000, seed: int = 7) -> dict:
    merged = [p for p in prs if p.merged]
    ai = [p for p in prs if p.ai_assisted]
    other = [p for p in prs if not p.ai_assisted]
    comparison = compare_cohorts(prs, n_perm, seed)
    strata = stratified(prs)
    overall = summarize(prs)
    overall["ai_share"] = (sum(p.ai_assisted for p in merged) / len(merged)) if merged else None
    return {
        "period": {
            "start": min((p.created_at for p in prs), default=None) and min(p.created_at for p in prs).date().isoformat(),
            "end": max((p.merged_at for p in merged), default=None) and max(p.merged_at for p in merged).date().isoformat(),
        },
        "overall": overall,
        "cohorts": {"ai": summarize(ai), "other": summarize(other)},
        "weekly": weekly(prs),
        "comparison": comparison,
        "stratified": strata,
        "caveats": caveats(prs, comparison, strata),
    }


def git_weekly(commits) -> list[dict]:
    """Commits per week, AI-assisted commit share and lines changed."""
    by_week: dict[date, list] = defaultdict(list)
    for c in commits:
        by_week[week_start(c.date.date())].append(c)
    return [
        {"week": w.isoformat(), "commits": len(g), "ai_commits": sum(c.ai_assisted for c in g),
         "lines": sum(c.additions + c.deletions for c in g)}
        for w, g in sorted(by_week.items())
    ]
