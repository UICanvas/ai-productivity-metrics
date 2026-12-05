from __future__ import annotations

import html
import math

W, H = 680, 230
ML, MR, MT, MB = 46, 12, 26, 32


def fmt_hours(h: float | None) -> str:
    if h is None:
        return "n/a"
    return f"{h / 24:.1f} d" if h >= 48 else f"{h:.1f} h"


def fmt_pct(v: float | None, signed: bool = False) -> str:
    if v is None:
        return "n/a"
    return f"{v:+.0f}%" if signed else f"{v:.0f}%"


def _nice_max(v: float) -> float:
    """Smallest axis max >= v that is 4 x a round step (1, 2, 2.5, 5 x 10^k)."""
    if v <= 0:
        return 4.0
    raw = v / 4
    exp = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * exp:
            return 4 * m * exp
    return 40 * exp


def _axes(labels: list[str], ymax: float, y_title: str) -> tuple[list[str], float, float]:
    pw, ph = W - ML - MR, H - MT - MB
    parts = []
    for i in range(5):
        v = ymax * i / 4
        y = MT + ph - ph * i / 4
        parts.append(f'<line class="grid" x1="{ML}" x2="{W - MR}" y1="{y:.1f}" y2="{y:.1f}"/>')
        label = f"{v:.0f}" if abs(v - round(v)) < 1e-9 else f"{v:.1f}"
        parts.append(f'<text class="axis" x="{ML - 6}" y="{y + 4:.1f}" text-anchor="end">{label}</text>')
    step = max(1, math.ceil(len(labels) / 8))
    n = max(len(labels), 1)
    for i, lab in enumerate(labels):
        if i % step == 0:
            x = ML + pw * (i + 0.5) / n
            parts.append(f'<text class="axis" x="{x:.1f}" y="{H - 10}" text-anchor="middle">{html.escape(lab[5:])}</text>')
    parts.append(f'<text class="axis" x="{ML - 36}" y="12" text-anchor="start">{html.escape(y_title)}</text>')
    return parts, pw, ph


def _flush_line_segment(parts: list[str], seg: list[tuple[float, float]], cls: str) -> None:
    if len(seg) > 1:
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in seg)
        parts.append(f'<polyline class="line {cls}" points="{pts}" fill="none"/>')
    for x, y in seg:
        parts.append(f'<circle class="dot {cls}" cx="{x:.1f}" cy="{y:.1f}" r="2.5"/>')


def stacked_bars(labels: list[str], series: list[tuple[str, str, list[float]]], y_title: str, desc: str) -> str:
    totals = [sum(s[2][i] for s in series) for i in range(len(labels))]
    ymax = _nice_max(max(totals, default=1))
    parts, pw, ph = _axes(labels, ymax, y_title)
    n = max(len(labels), 1)
    bw = pw / n * 0.7
    for i in range(len(labels)):
        x = ML + pw * i / n + (pw / n - bw) / 2
        base = MT + ph
        for _, cls, vals in series:
            h = ph * vals[i] / ymax
            base -= h
            if h > 0:
                parts.append(f'<rect class="{cls}" x="{x:.1f}" y="{base:.1f}" width="{bw:.1f}" height="{h:.1f}"/>')
    return _svg(parts, desc)


def line_chart(labels: list[str], series: list[tuple[str, str, list[float | None]]], y_title: str, desc: str,
               ymax: float | None = None) -> str:
    vals = [v for s in series for v in s[2] if v is not None]
    ymax = ymax or _nice_max(max(vals, default=1))
    parts, pw, ph = _axes(labels, ymax, y_title)
    n = max(len(labels), 1)
    for _, cls, data in series:
        seg: list[tuple[float, float]] = []
        for i, v in enumerate(data):
            if v is None:
                _flush_line_segment(parts, seg, cls)
                seg.clear()
                continue
            seg.append((ML + pw * (i + 0.5) / n, MT + ph - ph * min(v, ymax) / ymax))
        _flush_line_segment(parts, seg, cls)
        seg.clear()
    return _svg(parts, desc)


def _svg(parts: list[str], desc: str) -> str:
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{html.escape(desc)}" xmlns="http://www.w3.org/2000/svg">'
            + "".join(parts) + "</svg>")


def _legend(items: list[tuple[str, str]]) -> str:
    return '<div class="legend">' + "".join(
        f'<span><i class="sw {cls}"></i>{html.escape(name)}</span>' for name, cls in items) + "</div>"


def _kpi(label: str, value: str, sub: str = "") -> str:
    return (f'<div class="card"><div class="k">{html.escape(label)}</div><div class="v">{html.escape(value)}</div>'
            f'<div class="s">{html.escape(sub)}</div></div>')


def _reading(row: dict) -> str:
    if not row["enough_data"]:
        return "insufficient data"
    return "distinguishable from noise (p &lt; 0.05)" if row["p_value"] < 0.05 else "not distinguishable from noise"


def _note(s: dict) -> str:
    if not s["enough_data"]:
        return "too few PRs"
    return "small sample, treat with caution" if min(s["n_ai"], s["n_other"]) < 20 else ""


def _p(row: dict) -> str:
    return "n/a" if row["p_value"] is None else f"{row['p_value']:.3f}"


def _num(metric: str, v: float | None) -> str:
    if v is None:
        return "n/a"
    return fmt_hours(v) if metric.endswith("_h") else f"{v:.0f}" if metric == "size" else f"{v:.1f}"


CSS = """
:root{--bg:#fafaf9;--fg:#1c1917;--muted:#78716c;--card:#fff;--border:#e7e5e4;--ai:#2563eb;--other:#a8a29e}
@media (prefers-color-scheme:dark){:root{--bg:#171717;--fg:#f5f5f4;--muted:#a8a29e;--card:#232323;--border:#3a3a3a;--ai:#60a5fa;--other:#78716c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:980px;margin:0 auto;padding:28px 18px 60px}h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:34px 0 10px}
.sub{color:var(--muted);margin:0 0 20px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.k{font-size:12px;color:var(--muted)}.v{font-size:24px;font-weight:600}.s{font-size:12px;color:var(--muted)}
.chart{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px;overflow-x:auto}
svg{width:100%;height:auto;min-width:520px}svg .grid{stroke:var(--border);stroke-width:1}svg .axis{fill:var(--muted);font-size:10px}
.ai{fill:var(--ai);stroke:var(--ai)}.other{fill:var(--other);stroke:var(--other)}.line{stroke-width:2}.dot{stroke:none}
polyline.line{fill:none}.legend{display:flex;gap:16px;font-size:12px;color:var(--muted);margin:6px 2px 0}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}.sw.ai{background:var(--ai)}.sw.other{background:var(--other)}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;font-size:14px}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid var(--border)}th{font-size:12px;color:var(--muted);font-weight:600}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.wrap{overflow-x:auto}
.caveats{background:var(--card);border:1px solid var(--border);border-left:4px solid var(--muted);border-radius:6px;padding:8px 16px 8px 34px}
footer{margin-top:30px;color:var(--muted);font-size:12px}
"""


def render_html(report: dict, title: str = "AI productivity metrics") -> str:
    o, w = report["overall"], report["weekly"]
    labels = [x["week"] for x in w]
    esc = html.escape
    period = f'{report["period"]["start"]} to {report["period"]["end"]}' if report["period"]["start"] else "no data"

    kpis = "".join([
        _kpi("Merged PRs", str(o["merged"]), f'{o["opened"]} opened'),
        _kpi("Throughput", f'{o["throughput_per_week"]:.1f}/wk' if o["throughput_per_week"] else "n/a", "merged per week"),
        _kpi("Median cycle time", fmt_hours(o["median_cycle_h"]), f'p90 {fmt_hours(o["p90_cycle_h"])}'),
        _kpi("Median time to review", fmt_hours(o["median_first_review_h"])),
        _kpi("Median PR size", _num("size", o["median_size"]), "lines changed"),
        _kpi("AI-assisted share", fmt_pct(o["ai_share"] * 100 if o["ai_share"] is not None else None), "of merged PRs"),
        _kpi("Revert rate", fmt_pct(o["revert_rate"] * 100 if o["revert_rate"] is not None else None), "of merged PRs"),
    ])

    leg = _legend([("AI-assisted", "ai"), ("Other", "other")])
    c1 = stacked_bars(labels, [("AI-assisted", "ai", [x["merged_ai"] for x in w]), ("Other", "other", [x["merged_other"] for x in w])],
                      "PRs", "Merged pull requests per week, split by AI-assisted and other") if w else ""
    c2 = line_chart(labels, [("AI-assisted", "ai", [x["median_cycle_ai"] for x in w]), ("Other", "other", [x["median_cycle_other"] for x in w])],
                    "hours", "Median cycle time in hours per week, AI-assisted versus other") if w else ""
    c3 = line_chart(labels, [("AI share", "ai", [None if x["ai_share"] is None else x["ai_share"] * 100 for x in w])],
                    "% of merged", "Share of merged PRs that were AI-assisted, per week", ymax=100) if w else ""

    rows = "".join(
        f'<tr><td>{esc(r["label"])}</td><td class="n">{_num(r["metric"], r["median_ai"])} <small>(n={r["n_ai"]})</small></td>'
        f'<td class="n">{_num(r["metric"], r["median_other"])} <small>(n={r["n_other"]})</small></td>'
        f'<td class="n">{fmt_pct(r["delta_pct"], True)}</td>'
        f'<td class="n">{_p(r)}</td><td>{_reading(r)}</td></tr>'
        for r in report["comparison"])
    srows = "".join(
        f'<tr><td>{s["bucket"]}</td><td class="n">{fmt_hours(s["median_ai"])} <small>(n={s["n_ai"]})</small></td>'
        f'<td class="n">{fmt_hours(s["median_other"])} <small>(n={s["n_other"]})</small></td>'
        f'<td class="n">{fmt_pct(s["delta_pct"], True)}</td><td>{_note(s)}</td></tr>'
        for s in report["stratified"])
    cav = "".join(f"<li>{esc(c)}</li>" for c in report["caveats"])

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><style>{CSS}</style></head>
<body><main>
<h1>{esc(title)}</h1><p class="sub">Period: {esc(period)}</p>
<div class="grid">{kpis}</div>
<h2>Weekly throughput</h2><div class="chart">{c1}</div>{leg}
<h2>Median cycle time per week</h2><div class="chart">{c2}</div>{leg}
<h2>AI-assisted share over time</h2><div class="chart">{c3}</div>
<h2>AI-assisted vs other: medians</h2>
<div class="wrap"><table><thead><tr><th>Metric</th><th class="n">AI-assisted</th><th class="n">Other</th><th class="n">Difference</th><th class="n">p-value</th><th>Reading</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="sub">Difference is (AI-assisted minus other) as a percentage of the other median. p-values come from a permutation test on rank sums (equivalent to Mann-Whitney U); medians are shown because they are easier to read.</p>
<h2>Cycle time by PR size</h2>
<p class="sub">Comparing like with like: S is up to 100 changed lines, M up to 400, L above.</p>
<div class="wrap"><table><thead><tr><th>Size</th><th class="n">AI-assisted</th><th class="n">Other</th><th class="n">Difference</th><th>Note</th></tr></thead><tbody>{srows}</tbody></table></div>
<h2>Read this before drawing conclusions</h2><ul class="caveats">{cav}</ul>
<footer>Generated by aimetrics. Charts are inline SVG; this page has no external dependencies.</footer>
</main></body></html>"""
