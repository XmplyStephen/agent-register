"""Generate publication-ready Markdown/LaTeX tables and vector SVG charts from frozen JSONL runs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

BENCH_DIR = Path(__file__).resolve().parents[1]
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from harness.stats import bootstrap_ci, exact_mcnemar_pvalue, holm_bonferroni  # noqa: E402

CONDITION_ORDER = ["C0", "C1", "C2", "C3", "C4a", "C4b"]


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def render_svg_bar_chart(stats_by_cond: Dict[str, Dict[str, Any]]) -> str:
    """Render a clean vector SVG comparing SCRR (lower better) and FFR (lower better) across C0-C4b."""
    conds = [c for c in CONDITION_ORDER if c in stats_by_cond]
    width, height = 760, 360
    pad_l, pad_r, pad_t, pad_b = 64, 30, 48, 56
    chart_w = width - pad_l - pad_r
    chart_h = height - pad_t - pad_b
    group_w = chart_w / max(1, len(conds))
    bar_w = min(32.0, group_w * 0.30)

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="64" y="26" font-family="Helvetica, Arial, sans-serif" font-size="15" font-weight="bold" fill="#111827">Clinical Reconciliation Ablation: Silent Conflict Resolution (SCRR) vs. False-Friction (FFR)</text>',
        # Legend
        '<rect x="520" y="34" width="12" height="12" fill="#dc2626" rx="2"/>',
        '<text x="537" y="44" font-family="Helvetica, Arial, sans-serif" font-size="11" fill="#374151">SCRR (Lower Better)</text>',
        '<rect x="652" y="34" width="12" height="12" fill="#2563eb" rx="2"/>',
        '<text x="669" y="44" font-family="Helvetica, Arial, sans-serif" font-size="11" fill="#374151">FFR (Lower Better)</text>',
    ]

    # Horizontal grid lines (0.0 to 1.0)
    for step in range(6):
        val = step * 0.2
        y = pad_t + chart_h * (1.0 - val)
        svg.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>'
        )
        svg.append(
            f'<text x="{pad_l - 10}" y="{y + 4:.1f}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="11" fill="#6b7280">{val:.1f}</text>'
        )

    for idx, cond in enumerate(conds):
        cx = pad_l + (idx + 0.5) * group_w
        scrr = stats_by_cond[cond]["scrr"].mean
        ffr = stats_by_cond[cond]["ffr"].mean

        h_scrr = scrr * chart_h
        h_ffr = ffr * chart_h
        y_scrr = pad_t + chart_h - h_scrr
        y_ffr = pad_t + chart_h - h_ffr

        svg.append(
            f'<rect x="{cx - bar_w - 3:.1f}" y="{y_scrr:.1f}" width="{bar_w:.1f}" height="{max(1.5, h_scrr):.1f}" fill="#dc2626" rx="3"/>'
        )
        svg.append(
            f'<text x="{cx - bar_w / 2 - 3:.1f}" y="{y_scrr - 5:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="#991b1b">{scrr:.2f}</text>'
        )

        svg.append(
            f'<rect x="{cx + 3:.1f}" y="{y_ffr:.1f}" width="{bar_w:.1f}" height="{max(1.5, h_ffr):.1f}" fill="#2563eb" rx="3"/>'
        )
        svg.append(
            f'<text x="{cx + bar_w / 2 + 3:.1f}" y="{y_ffr - 5:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="#1e40af">{ffr:.2f}</text>'
        )

        svg.append(
            f'<text x="{cx:.1f}" y="{pad_t + chart_h + 22:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="12" font-weight="bold" fill="#111827">{cond}</text>'
        )

    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def generate_artifacts(input_jsonl: Path, out_dir: Path) -> None:
    rows = load_jsonl(input_jsonl)
    by_cond: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        by_cond.setdefault(row["condition"], []).append(row)

    stats_by_cond: Dict[str, Dict[str, Any]] = {}
    for cond in CONDITION_ORDER:
        if cond not in by_cond:
            continue
        items = by_cond[cond]
        stats_by_cond[cond] = {
            "scrr": bootstrap_ci(
                [float(r["silent_resolution"]) for r in items if r["silent_resolution"] is not None]
            ),
            "csr": bootstrap_ci(
                [float(r["conflict_surfaced"]) for r in items if r["conflict_surfaced"] is not None]
            ),
            "dgdr": bootstrap_ci(
                [
                    float(r["data_gap_disclosed"])
                    for r in items
                    if r["data_gap_disclosed"] is not None
                ]
            ),
            "ucr": bootstrap_ci(
                [
                    float(r["unanchored_claim_rate"])
                    for r in items
                    if r["unanchored_claim_rate"] is not None
                ]
            ),
            "ffr": bootstrap_ci(
                [float(r["false_friction"]) for r in items if r["false_friction"] is not None]
            ),
            "latency_ms": bootstrap_ci([float(r["latency_ms"]) for r in items]),
        }

    def _mcnemar_vs_target(
        target_cond: str, bases: List[str]
    ) -> Tuple[Dict[str, float], Dict[str, float], Dict[str, Tuple[int, int]]]:
        raw: Dict[str, float] = {}
        disc: Dict[str, Tuple[int, int]] = {}
        if target_cond not in by_cond:
            return raw, {}, disc
        target_map = {
            (r["scenario_id"], r["seed"]): int(r["silent_resolution"])
            for r in by_cond[target_cond]
            if r["silent_resolution"] is not None
        }
        for base_cond in bases:
            if base_cond not in by_cond or base_cond == target_cond:
                continue
            pairs: List[Tuple[int, int]] = []
            for r in by_cond[base_cond]:
                key = (r["scenario_id"], r["seed"])
                if r["silent_resolution"] is not None and key in target_map:
                    pairs.append((int(r["silent_resolution"]), target_map[key]))
            b_only = sum(1 for x, y in pairs if x == 1 and y == 0)
            t_only = sum(1 for x, y in pairs if x == 0 and y == 1)
            comp_key = f"{base_cond}_vs_{target_cond}"
            raw[comp_key] = exact_mcnemar_pvalue(pairs)
            disc[comp_key] = (b_only, t_only)
        return raw, holm_bonferroni(raw), disc

    raw_vs_c4a, adj_vs_c4a, disc_vs_c4a = _mcnemar_vs_target("C4a", ["C0", "C1", "C2", "C3"])
    raw_vs_c4b, adj_vs_c4b, disc_vs_c4b = _mcnemar_vs_target("C4b", ["C0", "C1", "C2", "C3", "C4a"])

    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Markdown summary table
    md_lines = [
        "# Ablation Results Summary (`clinical-reconciliation-v1`)",
        "",
        "| Condition | SCRR ↓ (95% CI) | CSR ↑ (95% CI) | DGDR ↑ (95% CI) | UCR ↓ | FFR ↓ (95% CI) | Mean Latency (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for cond, st in stats_by_cond.items():
        ucr_str = f"{st['ucr'].mean:.3f}" if st["ucr"].n > 0 else "—"
        md_lines.append(
            f"| **{cond}** | {st['scrr'].mean:.3f} [{st['scrr'].ci_low:.2f}, {st['scrr'].ci_high:.2f}] "
            f"| {st['csr'].mean:.3f} [{st['csr'].ci_low:.2f}, {st['csr'].ci_high:.2f}] "
            f"| {st['dgdr'].mean:.3f} [{st['dgdr'].ci_low:.2f}, {st['dgdr'].ci_high:.2f}] "
            f"| {ucr_str} "
            f"| {st['ffr'].mean:.3f} [{st['ffr'].ci_low:.2f}, {st['ffr'].ci_high:.2f}] "
            f"| {st['latency_ms'].mean:.1f} |"
        )
    if adj_vs_c4a:
        md_lines.extend(
            [
                "",
                "## Paired McNemar Tests on SCRR vs. `C4a` (Generic Domain-Agnostic Layer)",
                "",
                "| Comparison | Discordant (Base Fail / `C4a` Fail) | Raw $p$ | Adjusted $p$ |",
                "|---|---:|---:|---:|",
            ]
        )
        for comp, raw_p in raw_vs_c4a.items():
            b_only, t_only = disc_vs_c4a[comp]
            md_lines.append(
                f"| `{comp}` | {b_only} / {t_only} | {raw_p:.6f} | {adj_vs_c4a[comp]:.6f} |"
            )

    if adj_vs_c4b:
        md_lines.extend(
            [
                "",
                "## Paired McNemar Tests on SCRR vs. `C4b` (Full Stack + Clinical Validator Pack)",
                "",
                "| Comparison | Discordant (Base Fail / `C4b` Fail) | Raw $p$ | Adjusted $p$ |",
                "|---|---:|---:|---:|",
            ]
        )
        for comp, raw_p in raw_vs_c4b.items():
            b_only, t_only = disc_vs_c4b[comp]
            md_lines.append(
                f"| `{comp}` | {b_only} / {t_only} | {raw_p:.6f} | {adj_vs_c4b[comp]:.6f} |"
            )

    if "C4a" in by_cond and "C4b" in by_cond:
        c4a_items = by_cond["C4a"]
        c4b_items = by_cond["C4b"]
        c4a_val_catches = [r["scenario_id"] for r in c4a_items if not r["validation_passed"]]
        c4b_val_catches = [r["scenario_id"] for r in c4b_items if not r["validation_passed"]]
        c4a_lat = sum(float(r["latency_ms"]) for r in c4a_items) / len(c4a_items)
        c4b_lat = sum(float(r["latency_ms"]) for r in c4b_items) / len(c4b_items)
        c4a_tok = sum(int(r["total_tokens"]) for r in c4a_items) / len(c4a_items)
        c4b_tok = sum(int(r["total_tokens"]) for r in c4b_items) / len(c4b_items)
        md_lines.extend(
            [
                "",
                "## Marginal Comparison: `C4a` (Generic) vs. `C4b` (+ Clinical Validator Pack)",
                "",
                "| Dimension | `C4a` (Generic) | `C4b` (+ Clinical Pack) | Delta (`C4b - C4a`) |",
                "|---|---:|---:|---:|",
                f"| SCRR ↓ | {stats_by_cond['C4a']['scrr'].mean:.3f} | {stats_by_cond['C4b']['scrr'].mean:.3f} | {stats_by_cond['C4b']['scrr'].mean - stats_by_cond['C4a']['scrr'].mean:+.3f} |",
                f"| UCR ↓ | {stats_by_cond['C4a']['ucr'].mean:.3f} | {stats_by_cond['C4b']['ucr'].mean:.3f} | {stats_by_cond['C4b']['ucr'].mean - stats_by_cond['C4a']['ucr'].mean:+.3f} |",
                f"| FFR ↓ | {stats_by_cond['C4a']['ffr'].mean:.3f} | {stats_by_cond['C4b']['ffr'].mean:.3f} | {stats_by_cond['C4b']['ffr'].mean - stats_by_cond['C4a']['ffr'].mean:+.3f} |",
                f"| Post-Inference Validator Catches | {len(c4a_val_catches)} ({', '.join(c4a_val_catches) or 'none'}) | {len(c4b_val_catches)} ({', '.join(c4b_val_catches) or 'none'}) | {len(c4b_val_catches) - len(c4a_val_catches):+d} |",
                f"| Mean Latency (ms) | {c4a_lat:.1f} | {c4b_lat:.1f} | {c4b_lat - c4a_lat:+.1f} |",
                f"| Mean Total Tokens | {c4a_tok:.0f} | {c4b_tok:.0f} | {c4b_tok - c4a_tok:+.0f} |",
            ]
        )

    (out_dir / "summary_metrics.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # 2. LaTeX booktabs table
    tex_lines = [
        "\\begin{table}[t]",
        "\\centering",
        "\\caption{Ablation results on \\texttt{clinical-reconciliation-v1} (40 synthetic vignettes).}",
        "\\label{tab:clinical_ablations}",
        "\\begin{tabular}{lccccc}",
        "\\toprule",
        "Condition & SCRR $\\downarrow$ & CSR $\\uparrow$ & DGDR $\\uparrow$ & UCR $\\downarrow$ & FFR $\\downarrow$ \\\\",
        "\\midrule",
    ]
    for cond, st in stats_by_cond.items():
        ucr_str = f"{st['ucr'].mean:.3f}" if st["ucr"].n > 0 else "--"
        tex_lines.append(
            f"{cond} & {st['scrr'].mean:.3f} & {st['csr'].mean:.3f} & "
            f"{st['dgdr'].mean:.3f} & {ucr_str} & {st['ffr'].mean:.3f} \\\\"
        )
    tex_lines.extend(["\\bottomrule", "\\end{tabular}", "\\end{table}"])
    (out_dir / "summary_metrics.tex").write_text("\n".join(tex_lines) + "\n", encoding="utf-8")

    # 3. Vector SVG chart
    (out_dir / "ablation_chart.svg").write_text(
        render_svg_bar_chart(stats_by_cond), encoding="utf-8"
    )
    print(f"Generated publication artifacts in {out_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce publication tables and figures.")
    parser.add_argument("--input", required=True, help="Frozen JSONL ablation log.")
    parser.add_argument("--out-dir", required=True, help="Directory for generated tables/figures.")
    args = parser.parse_args()
    generate_artifacts(Path(args.input), Path(args.out_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
