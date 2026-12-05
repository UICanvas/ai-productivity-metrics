# ai-productivity-metrics

[![CI](https://github.com/UICanvas/ai-productivity-metrics/actions/workflows/ci.yml/badge.svg)](https://github.com/UICanvas/ai-productivity-metrics/actions)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Engineering delivery metrics from Git and pull-request data, with an **AI-assisted vs non-AI comparison that refuses to over-claim**. It outputs a single self-contained HTML dashboard (inline SVG, light and dark theme, no dependencies).

![Dashboard](docs/dashboard.png)

> The data in this screenshot and in `aimetrics sample` is **synthetic**. The generator deliberately bakes in effects (AI PRs a bit faster and larger) so there is something to display. They are **not findings about real teams**.

## Why this project

"Did AI make us faster?" is usually answered with a before/after chart and a lot of optimism. This tool treats it as a measurement problem:

- It reports **medians and p90**, not means, because cycle times are heavy-tailed.
- It tests whether a difference is **distinguishable from noise** and withholds p-values when samples are too small.
- It compares **within PR-size buckets**, so "AI is faster" is not just "AI PRs are smaller".
- It prints the **caveats** (self-reported labels, confounders, wall-clock time, no ranking individuals) on the dashboard itself.

On the bundled synthetic data the dashboard shows a 23% lower median cycle time for AI-assisted PRs, but a p-value of 0.165: *not distinguishable from noise*, while the 29% larger PR size *is* significant (p = 0.012). That is exactly the kind of result a naive chart would have reported as a win.

## Metrics

| Metric | Definition |
|---|---|
| Cycle time | PR opened to merged (hours) |
| Time to first review | PR opened to first review by someone other than the author |
| Lead time | First commit to merged |
| PR size | Additions + deletions |
| Review rounds | Number of `CHANGES_REQUESTED` reviews |
| Throughput | Merged PRs per week (ISO weeks, Monday start) |
| Revert rate | Merged PRs whose title starts with "Revert" |
| AI-assisted share | Merged PRs flagged AI-assisted |

Time metrics use merged PRs only. Negative or missing intervals are discarded rather than guessed.

## How "AI-assisted" is decided

Self-reported signals only, configurable via `AIConfig`: a PR label (`ai-assisted`, `copilot`, `claude`, ...), a marker in the PR body (`[ai-assisted]`), or a commit trailer (`Co-authored-by: Claude`, `Co-authored-by: GitHub Copilot`). Unlabelled AI use is counted as non-AI, which biases results toward "no difference". The tool does not try to detect AI-written code.

## Statistics

- **Test:** two-sided permutation test on the **rank sum** (equivalent to Mann-Whitney U), deterministic for a given seed. Rank-based tests suit skewed time data.
- **Why not difference in medians?** I started there. A unit test with perfectly separated groups returned p = 0.77, because the median difference saturates under shuffling. The rank-sum statistic fixed it, and that test now guards against regression.
- **Minimum samples:** p-values are withheld below 10 merged PRs per cohort (5 per size bucket).
- **Multiple comparisons:** five metrics are tested without correction. Treat a single p < 0.05 with suspicion.

## Quick start

```bash
git clone https://github.com/UICanvas/ai-productivity-metrics.git
cd ai-productivity-metrics
pip install -e ".[dev]"

aimetrics sample -o prs.json                       # synthetic demo data
aimetrics report prs.json -o dashboard.html        # open dashboard.html in a browser
aimetrics report prs.json --json report.json       # machine-readable report too
aimetrics git /path/to/repo --since 2026-01-01     # commits/week and AI-assisted commit share
pytest -q
```

### Real data

```bash
export GITHUB_TOKEN=...                            # a token with read access to the repo
aimetrics fetch owner/repo --max-prs 200 -o prs.json
aimetrics report prs.json -o dashboard.html
```

The GitHub fetcher costs 3 extra API calls per PR (details, reviews, commits), so mind rate limits. **It is a thin wrapper that is not covered by the offline tests**; the field mapping it relies on (`parse_github_pr`) is. You can also bring your own data: `prs.json` is a list of objects with the fields in `model.py`.

## Architecture

```
GitHub API / local git / JSON ─► ingest ─► PullRequest, Commit
                                              │
                      metrics: summarize, weekly, compare_cohorts (rank-sum permutation),
                               stratified (S/M/L), caveats
                                              │
                         build_report ─► dashboard.py (inline SVG + HTML)  /  JSON
```

```
src/aimetrics/   model, ingest, github, metrics, sample, dashboard, cli
tests/           20 tests: statistics, ingestion, git, reports, dashboard, CLI
docs/            dashboard screenshot
.github/         CI: lint, tests, end-to-end report run
```

## Limitations

- Times are **wall-clock hours** including nights and weekends. No working-hours calendar yet.
- **Correlation, not causation.** Cohorts also differ by task type, author experience and adoption timing. The size-bucket view reduces one confounder, not all.
- One repo at a time; no author-level adjustment, deliberately: these are team-level signals and should **not be used to rank individuals**.
- Revert rate is a crude quality proxy. Proper change-failure rate needs deployment or incident data.
- GitHub only for now (no GitLab/Bitbucket/Jira).

## Roadmap

- [ ] **M1:** Run on a real open-source repo and publish the findings, with the caveats, in `docs/`
- [ ] **M2:** Working-hours-aware cycle time and holiday calendars
- [ ] **M3:** Regression adjustment (cycle time ~ size + cohort + week) instead of stratification alone
- [ ] **M4:** DORA metrics: deployment frequency and change-failure rate from release/incident data
- [ ] **M5:** Bootstrap confidence intervals on the median difference
- [ ] **M6:** GitLab ingestion; scheduled report via GitHub Actions publishing to Pages

## Author

**Saumyasree Banerjee**: Applied AI Engineer / Application Architect, GenAI and AI developer tooling in financial services.

[LinkedIn](https://www.linkedin.com/in/YOUR_PROFILE) · [GitHub](https://github.com/UICanvas)

## License

MIT
