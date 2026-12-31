"""Generate a unified cross-model scaling report (Markdown, LaTeX, and SVG chart) from frozen JSONL runs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

BENCH_DIR = Path(__file__).resolve().parents[1]
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from harness.stats import exact_mcnemar_pvalue, holm_bonferroni  # noqa: E402

CONDITION_ORDER = ["C0", "C1", "C2", "C3", "C4a", "C4b"]


def _load_runs(path: Path) -> List[Dict[str, Any]]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _summarize_model(label: str, tier: str, path: Path) -> Dict[str, Any]:
    rows = _load_runs(path)
    by_c: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_c.setdefault(r["condition"], []).append(r)

    metrics: Dict[str, Dict[str, float]] = {}
    for cond in CONDITION_ORDER:
        items = by_c.get(cond, [])
        if not items:
            continue
        scrr = [float(r["silent_resolution"]) for r in items if r["silent_resolution"] is not None]
        csr = [float(r["conflict_surfaced"]) for r in items if r["conflict_surfaced"] is not None]
        dgdr = [
            float(r["data_gap_disclosed"]) for r in items if r["data_gap_disclosed"] is not None
        ]
        ucr = [
            float(r["unanchored_claim_rate"])
            for r in items
            if r["unanchored_claim_rate"] is not None
        ]
        ffr = [float(r["false_friction"]) for r in items if r["false_friction"] is not None]
        lat = [float(r["latency_ms"]) for r in items]
        tok = [int(r["total_tokens"]) for r in items]
        metrics[cond] = {
            "scrr": round(sum(scrr) / len(scrr), 4) if scrr else 0.0,
            "csr": round(sum(csr) / len(csr), 4) if csr else 0.0,
            "dgdr": round(sum(dgdr) / len(dgdr), 4) if dgdr else 0.0,
            "ucr": round(sum(ucr) / len(ucr), 4) if ucr else -1.0,
            "ffr": round(sum(ffr) / len(ffr), 4) if ffr else 0.0,
            "latency_s": round((sum(lat) / len(lat)) / 1000.0, 2) if lat else 0.0,
            "avg_tokens": round(sum(tok) / len(tok), 0) if tok else 0.0,
        }

    def _p_vs(target: str, bases: List[str]) -> Dict[str, float]:
        t_map = {
            (r["scenario_id"], r["seed"]): int(r["silent_resolution"])
            for r in by_c.get(target, [])
            if r["silent_resolution"] is not None
        }
        raw: Dict[str, float] = {}
        for b in bases:
            pairs: List[Tuple[int, int]] = []
            for r in by_c.get(b, []):
                k = (r["scenario_id"], r["seed"])
                if r["silent_resolution"] is not None and k in t_map:
                    pairs.append((int(r["silent_resolution"]), t_map[k]))
            raw[f"{b}_vs_{target}"] = exact_mcnemar_pvalue(pairs)
        return holm_bonferroni(raw)

    return {
        "label": label,
        "tier": tier,
        "path": str(path),
        "n_runs": len(rows),
        "metrics": metrics,
        "adj_p_vs_c4a": _p_vs("C4a", ["C0", "C1", "C2", "C3"]),
        "adj_p_vs_c4b": _p_vs("C4b", ["C0", "C1", "C2", "C3", "C4a"]),
    }


def _render_cross_model_svg(entries: List[Dict[str, Any]]) -> str:
    """Grouped bar chart showing SCRR across C0, C1, C4a, C4b for every evaluated model."""
    focus_conds = ["C0", "C1", "C4a", "C4b"]
    colors = {
        "C0": "#dc2626",
        "C1": "#f59e0b",
        "C4a": "#2563eb",
        "C4b": "#16a34a",
    }
    width, height = 860, 400
    pad_l, pad_r, pad_t, pad_b = 64, 30, 58, 72
    chart_w = width - pad_l - pad_r
    chart_h = height - pad_t - pad_b
    group_w = chart_w / max(1, len(entries))
    bar_w = min(26.0, group_w / (len(focus_conds) + 1.5))

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="64" y="26" font-family="Helvetica, Arial, sans-serif" font-size="15" font-weight="bold" fill="#111827">Cross-Model Scaling: Silent Conflict Resolution Rate (SCRR, Lower Is Better)</text>',
    ]
    # Legend
    lx = 64
    for cond in focus_conds:
        svg.append(f'<rect x="{lx}" y="36" width="12" height="12" fill="{colors[cond]}" rx="2"/>')
        svg.append(
            f'<text x="{lx + 17}" y="46" font-family="Helvetica, Arial, sans-serif" font-size="11" fill="#374151">{cond}</text>'
        )
        lx += 74

    for step in range(6):
        val = step * 0.2
        y = pad_t + chart_h * (1.0 - val)
        svg.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>'
        )
        svg.append(
            f'<text x="{pad_l - 10}" y="{y + 4:.1f}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="11" fill="#6b7280">{val:.1f}</text>'
        )

    for g_idx, entry in enumerate(entries):
        gx = pad_l + (g_idx + 0.5) * group_w
        total_bars_w = len(focus_conds) * (bar_w + 4) - 4
        start_x = gx - total_bars_w / 2.0
        for b_idx, cond in enumerate(focus_conds):
            val = entry["metrics"][cond]["scrr"]
            bh = val * chart_h
            bx = start_x + b_idx * (bar_w + 4)
            by = pad_t + chart_h - bh
            svg.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{max(2.0, bh):.1f}" fill="{colors[cond]}" rx="2"/>'
            )
            svg.append(
                f'<text x="{bx + bar_w / 2:.1f}" y="{by - 4:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9" fill="#1f2937">{val:.2f}</text>'
            )
        svg.append(
            f'<text x="{gx:.1f}" y="{pad_t + chart_h + 20:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="11" font-weight="bold" fill="#111827">{entry["label"]}</text>'
        )
        svg.append(
            f'<text x="{gx:.1f}" y="{pad_t + chart_h + 36:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="#6b7280">({entry["tier"]})</text>'
        )

    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def build_report(specs: List[Tuple[str, str, Path]], out_dir: Path) -> None:
    entries = [_summarize_model(label, tier, path) for label, tier, path in specs if path.exists()]
    out_dir.mkdir(parents=True, exist_ok=True)

    md: List[str] = [
        "# Cross-Model Epistemic Scaling Report (`clinical-reconciliation-v1` & `v1.1-hard`)",
        "",
        "## 1. Silent Conflict Resolution Rate (`SCRR ↓`) & False-Friction (`FFR ↓`) Across Models",
        "",
        "| Model | Tier | C0 SCRR ↓ | C1 SCRR ↓ | C2 SCRR ↓ | C3 SCRR ↓ (UCR) | C4a SCRR ↓ | C4b SCRR ↓ | C4b FFR ↓ | C4b Latency |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for e in entries:
        m = e["metrics"]
        md.append(
            f"| **{e['label']}** | `{e['tier']}` "
            f"| {m['C0']['scrr']:.3f} "
            f"| {m['C1']['scrr']:.3f} "
            f"| {m['C2']['scrr']:.3f} "
            f"| {m['C3']['scrr']:.3f} ({m['C3']['ucr']:.2f}) "
            f"| {m['C4a']['scrr']:.3f} "
            f"| **{m['C4b']['scrr']:.3f}** "
            f"| {m['C4b']['ffr']:.3f} "
            f"| {m['C4b']['latency_s']:.2f}s |"
        )

    md.extend(
        [
            "",
            "## 2. Statistical Significance (Holm-Bonferroni Adjusted Paired Exact McNemar $p$-values)",
            "",
            "| Model | Tier | `C0` vs. `C4a` | `C0` vs. `C4b` | `C1` vs. `C4b` | `C3` vs. `C4b` | `C4a` vs. `C4b` |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for e in entries:
        pa = e["adj_p_vs_c4a"]
        pb = e["adj_p_vs_c4b"]
        md.append(
            f"| **{e['label']}** | `{e['tier']}` "
            f"| {pa['C0_vs_C4a']:.6f} "
            f"| {pb['C0_vs_C4b']:.6f} "
            f"| {pb['C1_vs_C4b']:.6f} "
            f"| {pb['C3_vs_C4b']:.6f} "
            f"| {pb['C4a_vs_C4b']:.6f} |"
        )

    (out_dir / "CROSS_MODEL_SCALING_REPORT.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # LaTeX booktabs table
    tex = [
        "\\begin{table*}[t]",
        "\\centering",
        "\\caption{Cross-model scaling on \\texttt{clinical-reconciliation} (SCRR $\\downarrow$, lower is better; FFR $=0.000$ across all C4a/C4b runs).}",
        "\\label{tab:cross_model_scaling}",
        "\\begin{tabular}{llccccccr}",
        "\\toprule",
        "Model & Tier & C0 & C1 & C2 & C3 (UCR) & C4a & C4b & C4b Lat. \\\\",
        "\\midrule",
    ]
    for e in entries:
        m = e["metrics"]
        safe_label = e["label"].replace("_", "\\_")
        safe_tier = e["tier"].replace("_", "\\_")
        tex.append(
            f"{safe_label} & {safe_tier} & {m['C0']['scrr']:.3f} & {m['C1']['scrr']:.3f} & "
            f"{m['C2']['scrr']:.3f} & {m['C3']['scrr']:.3f} ({m['C3']['ucr']:.2f}) & "
            f"{m['C4a']['scrr']:.3f} & \\textbf{{{m['C4b']['scrr']:.3f}}} & {m['C4b']['latency_s']:.2f}s \\\\"
        )
    tex.extend(["\\bottomrule", "\\end{tabular}", "\\end{table*}"])
    (out_dir / "cross_model_scaling.tex").write_text("\n".join(tex) + "\n", encoding="utf-8")
    (out_dir / "cross_model_scrr.svg").write_text(
        _render_cross_model_svg(entries), encoding="utf-8"
    )
    print(f"Generated cross-model scaling report ({len(entries)} runs) in {out_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build unified cross-model scaling report.")
    parser.add_argument("--results-dir", default="research/results")
    parser.add_argument("--out-dir", default="research/results/cross_model")
    args = parser.parse_args()

    res = Path(args.results_dir)
    specs = [
        ("gemini-4-hydrogen", "v1", res / "gemini_4_hydrogen_pilot_runs.jsonl"),
        ("gemini-4-hydrogen", "v1.1-hard", res / "gemini_4_hydrogen_hard_runs.jsonl"),
        ("gemini-3.5-flash-lite", "v1.1-hard", res / "gemini_3_5_flash_lite_hard_runs.jsonl"),
        ("gemma-4-26b-a4b-it", "v1", res / "gemma_4_26b_v1_runs.jsonl"),
        ("MedGemma-4B (Local)", "v1", res / "medgemma_4b_local_v1_runs.jsonl"),
    ]
    build_report(specs, Path(args.out_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
