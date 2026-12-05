from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .dashboard import fmt_hours, render_html
from .ingest import commits_from_git, load_prs, save_prs
from .metrics import build_report, git_weekly
from .sample import generate_sample


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aimetrics")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sample", help="write synthetic PR data (demo only)")
    s.add_argument("-o", "--output", default="prs.json")
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--weeks", type=int, default=26)

    r = sub.add_parser("report", help="build the dashboard from a PR JSON file")
    r.add_argument("prs")
    r.add_argument("-o", "--output", default="dashboard.html")
    r.add_argument("--json", dest="json_out", help="also write the full report as JSON")
    r.add_argument("--title", default="AI productivity metrics")
    r.add_argument("--perms", type=int, default=2000, help="permutations for the significance test")

    g = sub.add_parser("git", help="commit activity and AI-assisted commit share from a local repo")
    g.add_argument("repo")
    g.add_argument("--since")

    f = sub.add_parser("fetch", help="download PRs from GitHub (needs network; token via GITHUB_TOKEN)")
    f.add_argument("repo", help="owner/name")
    f.add_argument("-o", "--output", default="prs.json")
    f.add_argument("--max-prs", type=int, default=100)

    args = ap.parse_args(argv)

    if args.cmd == "sample":
        prs = generate_sample(args.seed, args.weeks)
        save_prs(prs, args.output)
        print(f"wrote {len(prs)} synthetic PRs to {args.output} (demo data, not real findings)")
        return 0

    if args.cmd == "fetch":
        from .github import fetch_prs

        prs = fetch_prs(args.repo, os.getenv("GITHUB_TOKEN"), args.max_prs)
        save_prs(prs, args.output)
        print(f"wrote {len(prs)} PRs to {args.output}")
        return 0

    if args.cmd == "git":
        rows = git_weekly(commits_from_git(args.repo, args.since))
        print(f"{'week':<12}{'commits':>8}{'AI':>5}{'lines':>8}")
        for x in rows:
            print(f"{x['week']:<12}{x['commits']:>8}{x['ai_commits']:>5}{x['lines']:>8}")
        return 0

    prs = load_prs(args.prs)
    report = build_report(prs, n_perm=args.perms)
    Path(args.output).write_text(render_html(report, args.title), encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    o = report["overall"]
    print(f"{o['merged']} merged PRs · median cycle {fmt_hours(o['median_cycle_h'])} · dashboard written to {args.output}")
    for row in report["comparison"][:1]:
        p = "n/a" if row["p_value"] is None else f"{row['p_value']:.3f}"
        d = "n/a" if row["delta_pct"] is None else f"{row['delta_pct']:+.0f}%"
        print(f"cycle time AI vs other: {d} (p={p}, n={row['n_ai']}/{row['n_other']})", file=sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
