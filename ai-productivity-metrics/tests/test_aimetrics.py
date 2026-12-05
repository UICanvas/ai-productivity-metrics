import json
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aimetrics.cli import main
from aimetrics.dashboard import render_html
from aimetrics.ingest import (
    AIConfig,
    commits_from_git,
    load_prs,
    parse_github_pr,
    save_prs,
)
from aimetrics.metrics import (
    build_report,
    compare_cohorts,
    git_weekly,
    percentile,
    permutation_p,
    size_bucket,
    stratified,
    summarize,
    week_start,
    weekly,
)
from aimetrics.model import PullRequest
from aimetrics.sample import generate_sample

UTC = timezone.utc
T0 = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)  # a Monday


def pr(i, cycle_h=10.0, ai=False, size=100, merged=True, **kw):
    return PullRequest(id=i, author="a", title=f"t{i}", created_at=T0,
                       merged_at=T0 + timedelta(hours=cycle_h) if merged else None,
                       additions=size, deletions=0, ai_assisted=ai, **kw)


# ---- statistics ---------------------------------------------------------
def test_percentile_interpolates():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([10], 90) == 10
    assert percentile([], 50) is None
    assert percentile([0, 10], 90) == 9


def test_permutation_is_deterministic_and_sensible():
    a, b = [1.0] * 30, [10.0] * 30
    assert permutation_p(a, b, 500, seed=1) == permutation_p(a, b, 500, seed=1)
    assert permutation_p(a, b, 500) < 0.01
    assert permutation_p([5.0, 6.0, 7.0] * 10, [5.0, 6.0, 7.0] * 10, 500) == 1.0


# ---- PR model -----------------------------------------------------------
def test_time_metrics_and_unmerged_handling():
    p = pr(1, cycle_h=6.5, first_review_at=T0 + timedelta(hours=2), first_commit_at=T0 - timedelta(hours=3))
    assert p.cycle_time_h == 6.5 and p.first_review_h == 2.0 and p.lead_time_h == 9.5
    assert pr(2, merged=False).cycle_time_h is None
    bad = pr(3, first_review_at=T0 - timedelta(hours=1))
    assert bad.first_review_h is None  # time running backwards is rejected


def test_size_bucket_boundaries():
    assert [size_bucket(pr(i, size=s)) for i, s in enumerate([100, 101, 400, 401])] == ["S", "M", "M", "L"]


def test_week_start_is_monday():
    assert week_start(datetime(2026, 3, 8, tzinfo=UTC).date()).isoformat() == "2026-03-02"  # Sunday
    assert week_start(datetime(2026, 3, 9, tzinfo=UTC).date()).isoformat() == "2026-03-09"  # Monday


def test_summary_ignores_unmerged_for_times():
    s = summarize([pr(1, 10), pr(2, 20), pr(3, merged=False)])
    assert s["opened"] == 3 and s["merged"] == 2 and s["median_cycle_h"] == 15


def test_weekly_fills_empty_weeks_and_splits_cohorts():
    a = pr(1, 5, ai=True)
    b = pr(2, 5, ai=False)
    c = pr(3, 5)
    c.created_at = T0 + timedelta(weeks=2)
    c.merged_at = c.created_at + timedelta(hours=5)
    w = weekly([a, b, c])
    assert [x["merged"] for x in w] == [2, 0, 1]
    assert w[0]["merged_ai"] == 1 and w[1]["median_cycle_all"] is None


# ---- cohort comparison --------------------------------------------------
def test_clear_difference_is_flagged():
    prs = [pr(i, cycle_h=5 + (i % 3), ai=True) for i in range(40)] + \
          [pr(100 + i, cycle_h=15 + (i % 3), ai=False) for i in range(40)]
    row = next(r for r in compare_cohorts(prs, n_perm=500) if r["metric"] == "cycle_time_h")
    assert row["delta_pct"] < -50 and row["p_value"] < 0.01 and row["enough_data"]


def test_identical_cohorts_show_no_difference():
    prs = [pr(i, cycle_h=5 + (i % 5), ai=bool(i % 2)) for i in range(60)]
    row = next(r for r in compare_cohorts(prs, n_perm=500) if r["metric"] == "cycle_time_h")
    assert abs(row["delta_pct"]) < 25 and row["p_value"] > 0.2


def test_small_cohorts_withhold_p_value():
    prs = [pr(i, ai=True) for i in range(3)] + [pr(10 + i, ai=False) for i in range(30)]
    row = compare_cohorts(prs, n_perm=100)[0]
    assert row["p_value"] is None and not row["enough_data"]


def test_stratified_compares_within_size_buckets():
    prs = [pr(1, 4, ai=True, size=50)] * 6 + [pr(2, 8, ai=False, size=60)] * 6 + [pr(3, 20, ai=False, size=900)] * 6
    rows = {r["bucket"]: r for r in stratified(prs)}
    assert rows["S"]["delta_pct"] == -50 and rows["S"]["enough_data"]
    assert rows["L"]["median_ai"] is None and not rows["L"]["enough_data"]


# ---- ingestion ----------------------------------------------------------
def test_ai_detection_rules():
    cfg = AIConfig()
    assert cfg.is_ai(["AI-Assisted"])
    assert cfg.is_ai([], "Notes\n[ai-assisted]")
    assert cfg.is_ai([], "", ["fix\n\nCo-authored-by: Claude <noreply@anthropic.com>"])
    assert not cfg.is_ai(["bug"], "plain description", ["plain commit"])


def test_parse_github_pr_maps_fields():
    raw = {"number": 7, "user": {"login": "sam"}, "title": "Revert x", "body": "", "created_at": "2026-03-02T09:00:00Z",
           "merged_at": "2026-03-02T19:00:00Z", "additions": 30, "deletions": 10, "changed_files": 2,
           "labels": [{"name": "ai-assisted"}]}
    reviews = [{"submitted_at": "2026-03-02T10:00:00Z", "state": "CHANGES_REQUESTED", "user": {"login": "lee"}},
               {"submitted_at": "2026-03-02T09:30:00Z", "state": "COMMENTED", "user": {"login": "sam"}},  # author: ignored
               {"submitted_at": "2026-03-02T12:00:00Z", "state": "APPROVED", "user": {"login": "lee"}}]
    commits = [{"commit": {"author": {"date": "2026-03-02T08:00:00Z"}, "message": "wip"}}]
    p = parse_github_pr(raw, reviews, commits)
    assert (p.id, p.author, p.size, p.review_rounds) == (7, "sam", 40, 1)
    assert p.first_review_h == 1.0 and p.lead_time_h == 11.0 and p.cycle_time_h == 10.0
    assert p.ai_assisted and p.is_revert


def test_parse_github_pr_handles_missing_commit_author():
    raw = {"number": 8, "user": {"login": "sam"}, "title": "Fix", "body": "",
           "created_at": "2026-03-02T09:00:00Z", "merged_at": "2026-03-02T10:00:00Z",
           "labels": []}
    commits = [{"commit": {"author": None, "committer": {"date": "2026-03-02T08:30:00Z"},
                          "message": "fix"}}]
    p = parse_github_pr(raw, [], commits)
    assert p.lead_time_h == 1.5


def test_save_and_load_roundtrip():
    prs = generate_sample(seed=3, weeks=2)
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "prs.json"
        save_prs(prs, f)
        back = load_prs(f)
    assert len(back) == len(prs) and back[0].created_at == prs[0].created_at and back[0].labels == prs[0].labels


def test_git_ingestion_reads_commits_numstat_and_trailers():
    if not shutil.which("git"):
        return  # git not available: skip
    with tempfile.TemporaryDirectory() as d:
        def git(*a):
            subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@e.x", *a], check=True, capture_output=True)
        git("init", "-q")
        (Path(d) / "a.txt").write_text("1\n2\n3\n")
        git("add", ".")
        git("commit", "-q", "-m", "first")
        (Path(d) / "a.txt").write_text("1\n2\n3\n4\n5\n")
        git("add", ".")
        git("commit", "-q", "-m", "second\n\nCo-authored-by: Claude <noreply@anthropic.com>")
        commits = commits_from_git(d)
    assert len(commits) == 2
    newest = commits[0]
    assert newest.ai_assisted and newest.additions == 2 and newest.deletions == 0
    assert not commits[1].ai_assisted and commits[1].additions == 3
    assert sum(w["ai_commits"] for w in git_weekly(commits)) == 1


# ---- sample data, report, dashboard, CLI ---------------------------------
def test_sample_is_deterministic():
    a, b = generate_sample(5, 4), generate_sample(5, 4)
    assert [p.id for p in a] == [p.id for p in b] and [p.size for p in a] == [p.size for p in b]
    assert [p.size for p in generate_sample(6, 4)] != [p.size for p in a]


def test_report_structure_and_caveats():
    r = build_report(generate_sample(1, 12), n_perm=200)
    assert {"period", "overall", "cohorts", "weekly", "comparison", "stratified", "caveats"} <= set(r)
    assert 0 < r["overall"]["ai_share"] < 1
    assert any("correlation" in c for c in r["caveats"])
    one = build_report([pr(i) for i in range(5)], n_perm=50)
    assert any("one cohort" in c for c in one["caveats"])


def test_empty_input_does_not_crash():
    r = build_report([], n_perm=10)
    assert r["overall"]["merged"] == 0 and r["weekly"] == []
    assert "no data" in render_html(r)


def test_dashboard_is_valid_escaped_and_complete():
    html_text = render_html(build_report(generate_sample(2, 10), n_perm=200), title="<script>alert(1)</script>")
    assert "<script>alert(1)" not in html_text and "&lt;script&gt;" in html_text
    for needle in ("Weekly throughput", "Median cycle time per week", "Read this before drawing conclusions", "prefers-color-scheme"):
        assert needle in html_text
    svgs = [chunk[chunk.index("<svg"):chunk.index("</svg>") + 6] for chunk in html_text.split("<div class=\"chart\">")[1:]]
    assert len(svgs) == 3
    for s in svgs:
        ET.fromstring(s)  # well-formed XML


def test_cli_end_to_end():
    with tempfile.TemporaryDirectory() as d:
        prs, dash, js = (str(Path(d) / n) for n in ("prs.json", "dash.html", "r.json"))
        assert main(["sample", "-o", prs, "--weeks", "8"]) == 0
        assert main(["report", prs, "-o", dash, "--json", js, "--perms", "100"]) == 0
        assert "<svg" in Path(dash).read_text()
        assert json.loads(Path(js).read_text())["overall"]["merged"] > 0
