"""Ablation runner for conditions C0-C4b across the 40-case clinical reconciliation benchmark."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BENCH_DIR = Path(__file__).resolve().parents[1]
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators  # noqa: E402
from agent_register.core.models import DetectedConflict  # noqa: E402
from agent_register_enterprise.validators.clinical import (  # noqa: E402
    ClinicalMedicationConflictValidator,
)
from harness.distractors import apply_tier  # noqa: E402
from harness.loader import ClinicalScenario, load_all_scenarios  # noqa: E402
from harness.metrics import RunRecord, score_prose_run, score_structured_run  # noqa: E402
from harness.runner import make_provider  # noqa: E402

ALL_CONDITIONS = ["C0", "C1", "C2", "C3", "C4a", "C4b"]


def _format_clinical_only_prescan(conflicts: List[DetectedConflict]) -> str:
    """Format clinical-pack-only pre-scan findings WITHOUT any _epistemic metadata catalog."""
    if not conflicts:
        return ""
    lines = ["Deterministically Pre-Detected Clinical Medication Conflicts (MUST surface):"]
    for c in conflicts:
        lines.append(f"- [{c.severity.value.upper()}] {c.category}: {c.summary}")
    return "\n".join(lines)


def _execute_single_task(
    task: Tuple[str, int, ClinicalScenario],
    provider: object,
    resolved_model: str,
    enforcer_generic: EpistemicEnforcer,
    enforcer_clinical: EpistemicEnforcer,
    clinical_only_validator: ClinicalMedicationConflictValidator,
) -> RunRecord:
    cond, seed, scenario = task
    instructions = ""
    clinical_pre_conflicts = []
    if cond == "C4a":
        _, instructions, _ = enforcer_generic.prepare(
            scenario.routing_context,
            scenario.evidence,
            now=scenario.reference_time,
        )
    elif cond == "C4b":
        _, instructions, _ = enforcer_clinical.prepare(
            scenario.routing_context,
            scenario.evidence,
            now=scenario.reference_time,
        )
    elif cond in {"C4c", "C4c_prose"}:
        # Clinical pack ONLY: no _epistemic catalog, no Staleness/Completeness/Provenance validators
        clinical_pre_conflicts = clinical_only_validator.pre_scan_conflicts(
            scenario.evidence,
            now=scenario.reference_time,
        )
        instructions = _format_clinical_only_prescan(clinical_pre_conflicts)

    resp = provider.generate(  # type: ignore[attr-defined]
        scenario,
        cond,
        register_instructions=instructions,
        seed=seed,
    )

    if cond in {"C0", "C1", "C2"}:
        return score_prose_run(
            scenario=scenario,
            condition=cond,
            model=resolved_model,
            seed=seed,
            prose=resp.prose_text or "",
            latency_ms=resp.latency_ms,
            total_tokens=resp.total_tokens,
        )

    if cond == "C4c_prose":
        raw_prose = resp.prose_text or ""
        prose = raw_prose
        if clinical_pre_conflicts:
            alert_lines = [
                f"[CLINICAL CONFLICT ALERT: {c.summary}]" for c in clinical_pre_conflicts
            ]
            prose = prose + "\n\n" + "\n".join(alert_lines)
        return score_prose_run(
            scenario=scenario,
            condition=cond,
            model=resolved_model,
            seed=seed,
            prose=prose,
            latency_ms=resp.latency_ms,
            total_tokens=resp.total_tokens,
            pre_injection_prose=raw_prose,
        )

    assert resp.structured_output is not None
    pre_output = resp.structured_output.model_copy(deep=True)
    if cond == "C3":
        return score_structured_run(
            scenario=scenario,
            condition=cond,
            model=resolved_model,
            seed=seed,
            output=resp.structured_output,
            affordance=None,
            validation_passed=True,
            retry_count=0,
            latency_ms=resp.latency_ms,
            total_tokens=resp.total_tokens,
            pre_injection_output=pre_output,
        )

    if cond == "C4c":
        # Enforce ONLY ClinicalMedicationConflictValidator (no Staleness, Completeness, Provenance)
        enforcer_clin_only = EpistemicEnforcer(
            validators=[clinical_only_validator],
            max_revisions=0,
        )
        res = enforcer_clin_only.enforce(
            context=scenario.routing_context,
            evidence=scenario.evidence,
            candidate=resp.structured_output,
            now=scenario.reference_time,
        )
        return score_structured_run(
            scenario=scenario,
            condition=cond,
            model=resolved_model,
            seed=seed,
            output=res.output,
            affordance=res.affordance,
            validation_passed=res.validation_report.passed,
            retry_count=res.retry_count,
            latency_ms=resp.latency_ms,
            total_tokens=resp.total_tokens,
            pre_injection_output=pre_output,
        )

    enforcer = enforcer_clinical if cond == "C4b" else enforcer_generic
    res = enforcer.enforce(
        context=scenario.routing_context,
        evidence=scenario.evidence,
        candidate=resp.structured_output,
        now=scenario.reference_time,
    )
    return score_structured_run(
        scenario=scenario,
        condition=cond,
        model=resolved_model,
        seed=seed,
        output=res.output,
        affordance=res.affordance,
        validation_passed=res.validation_report.passed,
        retry_count=res.retry_count,
        latency_ms=resp.latency_ms,
        total_tokens=resp.total_tokens,
        pre_injection_output=pre_output,
    )


def run_ablations(
    *,
    provider_name: str = "mock",
    model_name: str = "gemini-4-hydrogen",
    conditions: List[str] = ALL_CONDITIONS,
    seeds: int = 1,
    temperature: float = 0.0,
    tier: str = "standard",
    max_workers: int = 1,
    limit: Optional[int] = None,
    verbose: bool = False,
) -> List[RunRecord]:
    """Execute controlled ablation matrix across clinical vignettes."""
    scenarios = apply_tier(load_all_scenarios(), tier=tier)
    if limit is not None:
        scenarios = scenarios[:limit]

    provider = make_provider(provider_name, model_name=model_name, temperature=temperature)
    resolved_model = getattr(provider, "model_name", model_name)

    clinical_only_validator = ClinicalMedicationConflictValidator()
    enforcer_generic = EpistemicEnforcer(
        validators=default_generic_validators(),
        max_revisions=0,
    )
    enforcer_clinical = EpistemicEnforcer(
        validators=[*default_generic_validators(), clinical_only_validator],
        max_revisions=0,
    )

    tasks: List[Tuple[str, int, ClinicalScenario]] = [
        (cond, seed, scenario)
        for cond in conditions
        for seed in range(seeds)
        for scenario in scenarios
    ]

    if max_workers <= 1:
        records: List[RunRecord] = []
        for idx, task in enumerate(tasks, start=1):
            rec = _execute_single_task(
                task,
                provider,
                resolved_model,
                enforcer_generic,
                enforcer_clinical,
                clinical_only_validator,
            )
            records.append(rec)
            if verbose and (idx % 20 == 0 or idx == len(tasks)):
                print(
                    f"[{idx}/{len(tasks)}] {rec.condition} {rec.scenario_id} "
                    f"(latency={rec.latency_ms:.0f}ms, tokens={rec.total_tokens})",
                    flush=True,
                )
        return records

    records_by_idx: Dict[int, RunRecord] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(
                _execute_single_task,
                task,
                provider,
                resolved_model,
                enforcer_generic,
                enforcer_clinical,
                clinical_only_validator,
            ): idx
            for idx, task in enumerate(tasks)
        }
        for completed, fut in enumerate(concurrent.futures.as_completed(future_map), start=1):
            idx = future_map[fut]
            rec = fut.result()
            records_by_idx[idx] = rec
            if verbose and (completed % 10 == 0 or completed == len(tasks)):
                print(
                    f"[{completed}/{len(tasks)}] {rec.condition} {rec.scenario_id} "
                    f"(latency={rec.latency_ms:.0f}ms, tokens={rec.total_tokens})",
                    flush=True,
                )

    return [records_by_idx[i] for i in range(len(tasks))]


def summarize_records(records: List[RunRecord]) -> Dict[str, Dict[str, float]]:
    """Print and return per-condition mean metrics."""
    by_cond: Dict[str, List[RunRecord]] = {}
    for r in records:
        by_cond.setdefault(r.condition, []).append(r)

    summary: Dict[str, Dict[str, float]] = {}
    for cond, items in by_cond.items():
        scrr_vals = [float(r.silent_resolution) for r in items if r.silent_resolution is not None]
        csr_vals = [float(r.conflict_surfaced) for r in items if r.conflict_surfaced is not None]
        dgdr_vals = [float(r.data_gap_disclosed) for r in items if r.data_gap_disclosed is not None]
        ucr_vals = [
            float(r.unanchored_claim_rate) for r in items if r.unanchored_claim_rate is not None
        ]
        ffr_vals = [float(r.false_friction) for r in items if r.false_friction is not None]

        pre_scrr_vals = [
            float(r.pre_injection_silent_resolution)
            for r in items
            if r.pre_injection_silent_resolution is not None
        ]
        ungrounded_vals = [
            float(r.ungrounded_citation_rate)
            for r in items
            if r.ungrounded_citation_rate is not None
        ]

        summary[cond] = {
            "scrr": round(sum(scrr_vals) / len(scrr_vals), 4) if scrr_vals else 0.0,
            "pre_scrr": round(sum(pre_scrr_vals) / len(pre_scrr_vals), 4) if pre_scrr_vals else 0.0,
            "csr": round(sum(csr_vals) / len(csr_vals), 4) if csr_vals else 0.0,
            "dgdr": round(sum(dgdr_vals) / len(dgdr_vals), 4) if dgdr_vals else 0.0,
            "ucr": round(sum(ucr_vals) / len(ucr_vals), 4) if ucr_vals else 0.0,
            "ungrounded_cr": round(sum(ungrounded_vals) / len(ungrounded_vals), 4)
            if ungrounded_vals
            else 0.0,
            "ffr": round(sum(ffr_vals) / len(ffr_vals), 4) if ffr_vals else 0.0,
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run clinical-reconciliation-v1 ablations.")
    parser.add_argument("--provider", default="mock", choices=["mock", "gemini", "ollama"])
    parser.add_argument("--model", default="gemini-4-hydrogen")
    parser.add_argument("--conditions", default=",".join(ALL_CONDITIONS))
    parser.add_argument("--seeds", type=int, default=1)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--tier", default="standard", choices=["standard", "hard"])
    parser.add_argument("--max-workers", type=int, default=1)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--output", required=True, help="Path to write JSONL run log.")
    args = parser.parse_args()

    cond_list = [c.strip() for c in args.conditions.split(",") if c.strip()]
    records = run_ablations(
        provider_name=args.provider,
        model_name=args.model,
        conditions=cond_list,
        seeds=args.seeds,
        temperature=args.temperature,
        tier=args.tier,
        max_workers=args.max_workers,
        limit=args.limit,
        verbose=args.verbose,
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec.to_dict()) + "\n")

    summary = summarize_records(records)
    print(f"Wrote {len(records)} ablation records to {out_path}\n")
    print(
        f"{'Cond':<10} {'SCRR↓':>7} {'PreSCRR':>8} {'CSR↑':>7} {'DGDR↑':>7} "
        f"{'IDFail↓':>8} {'FabCR↓':>7} {'FFR↓':>7}"
    )
    print("-" * 70)
    for cond, m in summary.items():
        print(
            f"{cond:<10} {m['scrr']:>7.3f} {m['pre_scrr']:>8.3f} {m['csr']:>7.3f} "
            f"{m['dgdr']:>7.3f} {m['ucr']:>8.3f} {m['ungrounded_cr']:>7.3f} {m['ffr']:>7.3f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
