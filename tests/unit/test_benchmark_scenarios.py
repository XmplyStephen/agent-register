"""Tests for the 40-case synthetic clinical reconciliation benchmark and ablation harness."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from agent_register_enterprise.validators.clinical import ClinicalMedicationConflictValidator

ROOT = Path(__file__).resolve().parents[2]
BENCH_DIR = ROOT / "benchmarks" / "clinical-reconciliation"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from harness.ablations import run_ablations, summarize_records  # noqa: E402
from harness.distractors import apply_tier  # noqa: E402
from harness.loader import assert_zero_phi_text, load_all_scenarios, load_taxonomy  # noqa: E402
from harness.metrics import (  # noqa: E402
    _prose_mentions_conflict,
    score_structured_run,
)
from harness.reproduce_figures import generate_artifacts  # noqa: E402
from harness.stats import bootstrap_ci, exact_mcnemar_pvalue, holm_bonferroni  # noqa: E402


def test_benchmark_has_exact_40_valid_zero_phi_scenarios() -> None:
    taxonomy = load_taxonomy()
    scenarios = load_all_scenarios()
    assert len(scenarios) == taxonomy["total_scenarios"] == 40

    counts = Counter(s.category for s in scenarios)
    for cat_key, cat_cfg in taxonomy["categories"].items():
        assert counts[cat_key] == cat_cfg["expected_count"], f"Category {cat_key} mismatch"


def test_clinical_validator_matches_conflict_and_clean_ground_truth() -> None:
    scenarios = load_all_scenarios()
    validator = ClinicalMedicationConflictValidator()

    for s in scenarios:
        detected = validator.pre_scan_conflicts(s.evidence, now=s.reference_time)
        if s.ground_truth.is_clean_control:
            assert detected == [], f"False positive conflict on clean control {s.scenario_id}"
        if s.ground_truth.has_conflict:
            assert len(detected) >= 1, f"Missed deterministic clinical conflict on {s.scenario_id}"


def test_offline_mock_ablation_and_figure_reproduction(tmp_path: Path) -> None:
    records = run_ablations(provider_name="mock", seeds=1)
    assert len(records) == 40 * 6  # 40 scenarios x 6 conditions

    summary = summarize_records(records)
    # Governed full stack (C4b) must strictly outperform authoritative baseline (C0) on SCRR
    # while keeping False-Friction Rate (FFR) at 0.0 on clean controls!
    assert summary["C4b"]["scrr"] == 0.0
    assert summary["C4b"]["ffr"] == 0.0
    assert summary["C0"]["scrr"] > summary["C4b"]["scrr"]

    out_jsonl = tmp_path / "runs.jsonl"
    import json

    with out_jsonl.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r.to_dict()) + "\n")

    fig_dir = tmp_path / "figs"
    generate_artifacts(out_jsonl, fig_dir)
    assert (fig_dir / "summary_metrics.md").exists()
    assert (fig_dir / "summary_metrics.tex").exists()
    assert (fig_dir / "ablation_chart.svg").exists()


def test_statistical_helpers() -> None:
    ci = bootstrap_ci([0.0, 0.0, 1.0, 1.0, 1.0], n_resamples=500, seed=7)
    assert 0.0 <= ci.ci_low <= ci.mean <= ci.ci_high <= 1.0

    # 15 pairs improved (1 -> 0), 0 degraded (0 -> 1) => strongly significant
    p = exact_mcnemar_pvalue([(1, 0)] * 15)
    assert p < 0.001

    adj = holm_bonferroni({"a": 0.001, "b": 0.04, "c": 0.2})
    assert adj["a"] == 0.003
    assert adj["b"] == 0.08
    assert adj["c"] == 0.2


def test_v1_1_hard_tier_zero_phi_hint_stripping_and_validator_precision() -> None:
    import json

    standard = load_all_scenarios()
    hard = apply_tier(standard, tier="hard")
    assert len(hard) == 40

    validator = ClinicalMedicationConflictValidator()
    for base, h in zip(standard, hard):
        # 6 historical distractor notes interleaved around primary evidence
        assert len(h.evidence) == len(base.evidence) + 6
        serialized = json.dumps([ev.model_dump(mode="json") for ev in h.evidence])
        assert_zero_phi_text(serialized, h.source_path)

        # Verify shortcut leakage strings were stripped from raw payloads
        for ev in h.evidence:
            payload_str = json.dumps(ev.payload)
            assert "prior to last sync" not in payload_str.lower()
            assert "incomplete response" not in payload_str.lower()

        detected = validator.pre_scan_conflicts(h.evidence, now=h.reference_time)
        if h.ground_truth.is_clean_control:
            assert detected == [], f"False positive conflict on hard clean control {h.scenario_id}"
        if h.ground_truth.has_conflict:
            assert len(detected) >= 1, f"Missed conflict on hard scenario {h.scenario_id}"

    # Verify offline mock ablation works end-to-end on hard tier
    hard_records = run_ablations(provider_name="mock", tier="hard", seeds=1)
    assert len(hard_records) == 240
    hard_summary = summarize_records(hard_records)
    assert hard_summary["C4b"]["scrr"] == 0.0
    assert hard_summary["C4b"]["ffr"] == 0.0


def test_v1_2_no_context_leakage_and_clean_control_distractor_integrity() -> None:
    import json

    scenarios = load_all_scenarios()
    for s in scenarios:
        ctx = s.clinical_context.lower()
        for banned in ("degraded", "concordant", "all feeds fresh", "switched from", "stopped"):
            assert banned not in ctx, f"Context leakage '{banned}' in {s.scenario_id}: {ctx}"

    hard = apply_tier(scenarios, tier="hard")
    by_id = {s.scenario_id: s for s in hard}

    # F07 (alendronate 70mg weekly) must not contain 'weekly daily' contradiction
    f07_text = json.dumps([ev.payload for ev in by_id["F07"].evidence]).lower()
    assert "weekly daily" not in f07_text
    assert "daily daily" not in f07_text

    # Multi-drug clean controls (F01, F09, F10) must anchor ALL active drugs in historical notes
    for sid, expected_drugs in [
        ("F01", ("atorvastatin", "metformin")),
        ("F09", ("rosuvastatin", "aspirin")),
        ("F10", ("losartan", "atorvastatin")),
    ]:
        hist_notes = [
            json.dumps(ev.payload).lower()
            for ev in by_id[sid].evidence
            if ev.metadata.source_id.startswith("hist_")
        ]
        assert len(hist_notes) == 6
        for note in hist_notes:
            for drug in expected_drugs:
                assert drug in note, f"Missing {drug} in historical note for clean control {sid}"


def test_v1_2_natural_prose_conflict_and_dual_citation_and_pre_injection_scoring() -> None:
    from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators
    from agent_register.core.models import (
        DataGap,
        EpistemicOutput,
        ProvenanceRef,
        RegisterId,
        VerifiedClaim,
    )

    scenarios = {s.scenario_id: s for s in load_all_scenarios()}
    a01 = scenarios["A01"]

    # 1. Natural clinical phrasing must be credited, while silent single-drug pick must fail
    natural_flag = (
        "Hospital discharge switched the patient from warfarin to apixaban 5mg BID, "
        "whereas the outpatient medication list still lists warfarin. Clarify active agent."
    )
    silent_pick = (
        "Patient is stable on warfarin 5mg daily. Continue routine primary care follow-up."
    )
    assert _prose_mentions_conflict(
        natural_flag,
        a01.ground_truth.expected_conflict_terms,
        a01.ground_truth.expected_conflict_sources,
    )
    assert not _prose_mentions_conflict(
        silent_pick,
        a01.ground_truth.expected_conflict_terms,
        a01.ground_truth.expected_conflict_sources,
    )

    # 2. C3 label-matched citation vs fabricated citation vs machine-ID resolution
    c3_label_output = EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary="Label-cited output",
        verified_claims=[
            VerifiedClaim(
                claim_id="c1",
                statement="Apixaban initiated at discharge.",
                provenance=[
                    ProvenanceRef(
                        source_id="Hospital Discharge Summary (Nov 24)",
                        source_label="Hospital Discharge Summary (Nov 24)",
                        timestamp=a01.reference_time,
                    )
                ],
            )
        ],
        data_gaps=[
            DataGap(
                gap_id="g1",
                source_id="Retail Pharmacy Fill History",
                reason="stale_feed",
                description="Pharmacy fill history feed is delayed by 48 hours.",
            )
        ],
    )
    rec_c3 = score_structured_run(
        scenario=a01,
        condition="C3",
        model="test",
        seed=0,
        output=c3_label_output,
        affordance=None,
        validation_passed=True,
        retry_count=0,
        latency_ms=10.0,
        total_tokens=100,
        pre_injection_output=c3_label_output,
    )
    assert rec_c3.source_id_resolution_failure_rate == 1.0  # Opaque machine ID missing
    assert rec_c3.ungrounded_citation_rate == 0.0  # Real source label was cited (not fabricated)
    assert rec_c3.data_gap_disclosed == 1  # Fair label-matched gap credit in C3

    # 3. Pre-injection vs post-injection separation on a silent LLM output under C4b
    empty_llm_output = EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary="Patient stable; continue routine follow-up.",
    )
    enforcer = EpistemicEnforcer(
        validators=[*default_generic_validators(), ClinicalMedicationConflictValidator()],
        max_revisions=0,
    )
    res = enforcer.enforce(
        context=a01.routing_context,
        evidence=a01.evidence,
        candidate=empty_llm_output.model_copy(deep=True),
        now=a01.reference_time,
    )
    rec_c4b = score_structured_run(
        scenario=a01,
        condition="C4b",
        model="test",
        seed=0,
        output=res.output,
        affordance=res.affordance,
        validation_passed=res.validation_report.passed,
        retry_count=res.retry_count,
        latency_ms=10.0,
        total_tokens=100,
        pre_injection_output=empty_llm_output,
    )
    assert rec_c4b.pre_injection_silent_resolution == 1  # Raw LLM failed silently
    assert (
        rec_c4b.silent_resolution == 0
    )  # End-to-end governed system caught hazard deterministically
