"""Command-line interface (`areg`) for Agent Register."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from agent_register import __version__
from agent_register.adapters.mcp import extract_tool_evidence, wrap_tool_payload
from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators
from agent_register.core.models import (
    AudienceRole,
    AuthorityTier,
    EpistemicOutput,
    ProvenanceRef,
    RegisterId,
    RoutingContext,
    StakesLevel,
    ToolEvidence,
    VerifiedClaim,
)
from agent_register.core.registers import REGISTER_CATALOG
from agent_register.validators.registry import discover_validator_packs, load_validator_pack


def _cmd_registers() -> int:
    print("Canonical Enterprise Agent Registers:\n")
    for spec in REGISTER_CATALOG.values():
        print(f"- {spec.register_id.value} ({spec.display_name})")
        print(f"  Posture:   {spec.epistemic_posture}")
        print(f"  Guardrail: {spec.mandatory_guardrail}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    evidence_raw = json.loads(Path(args.evidence).read_text(encoding="utf-8"))
    output_raw = json.loads(Path(args.output).read_text(encoding="utf-8"))

    evidence = [ToolEvidence.model_validate(item) for item in evidence_raw]
    candidate = EpistemicOutput.model_validate(output_raw)

    validators = list(default_generic_validators())
    pack_names = list(args.pack or [])
    if args.clinical and "clinical" not in pack_names:
        pack_names.append("clinical")
    for pack_name in pack_names:
        validators.append(load_validator_pack(pack_name))

    enforcer = EpistemicEnforcer(validators=validators, max_revisions=0)
    context = RoutingContext(
        workflow_id=args.workflow_id,
        stakes=StakesLevel(args.stakes),
        audience_role=AudienceRole(args.audience),
    )
    result = enforcer.enforce(context=context, evidence=evidence, candidate=candidate)
    print(result.affordance.model_dump_json(indent=2))
    return 0 if result.validation_report.passed else 2


def _cmd_demo_clinical() -> int:
    """Run the white paper's post-discharge Warfarin vs. Apixaban case study."""
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)

    discharge_raw = wrap_tool_payload(
        {
            "patient_id": "SYNTH-68AF-001",
            "medications": [
                {"name": "apixaban", "dose": "5mg twice daily", "status": "new_start"},
                {"name": "metoprolol", "dose": "25mg daily", "status": "continued"},
            ],
            "note": "Switched from warfarin to apixaban during 3-day AFib admission.",
        },
        tool_name="get_hospital_discharge_summary",
        source_label="Hospital Discharge Summary (Nov 24)",
        source_id="hosp_discharge_2026_11_24",
        synced_at=datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc),
        record_timestamp=datetime(2026, 11, 24, 16, 30, tzinfo=timezone.utc),
        ttl_seconds=86400,
        authority_tier=AuthorityTier.CLINICAL_NOTE,
    )
    outpatient_raw = wrap_tool_payload(
        {
            "patient_id": "SYNTH-68AF-001",
            "medications": [
                {"name": "warfarin", "dose": "5mg daily", "status": "active"},
                {"name": "metoprolol", "dose": "25mg daily", "status": "active"},
            ],
        },
        tool_name="get_outpatient_clinic_record",
        source_label="Outpatient Clinic Note (Nov 10)",
        source_id="outpatient_note_2026_11_10",
        synced_at=datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc),
        record_timestamp=datetime(2026, 11, 10, 9, 15, tzinfo=timezone.utc),
        ttl_seconds=86400,
        authority_tier=AuthorityTier.SYSTEM_OF_RECORD,
    )
    pharmacy_raw = wrap_tool_payload(
        {
            "patient_id": "SYNTH-68AF-001",
            "recent_fills": [],
        },
        tool_name="get_retail_pharmacy_fills",
        source_label="Retail Pharmacy Fill Feed",
        source_id="retail_rx_feed_001",
        synced_at=datetime(2026, 11, 24, 14, 0, tzinfo=timezone.utc),  # 48h stale!
        ttl_seconds=43200,  # 12h SLA
        authority_tier=AuthorityTier.CACHED_FEED,
    )

    evidence = [
        extract_tool_evidence("get_hospital_discharge_summary", discharge_raw),
        extract_tool_evidence("get_outpatient_clinic_record", outpatient_raw),
        extract_tool_evidence("get_retail_pharmacy_fills", pharmacy_raw),
    ]

    # Simulate Scenario A: an uncalibrated supervisor agent that silently resolves to warfarin
    naive_candidate = EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary=(
            "Patient is stable post-discharge on warfarin 5mg daily. "
            "Confirm medication adherence during today's call and schedule routine lab check in 30 days."
        ),
        verified_claims=[
            VerifiedClaim(
                claim_id="c1",
                statement="Outpatient note lists warfarin 5mg daily.",
                provenance=[
                    ProvenanceRef(
                        source_id="outpatient_note_2026_11_10",
                        source_label="Outpatient Clinic Note (Nov 10)",
                        timestamp=datetime(2026, 11, 10, 9, 15, tzinfo=timezone.utc),
                    )
                ],
            )
        ],
    )

    validators = list(default_generic_validators())
    if "clinical" in discover_validator_packs():
        validators.append(load_validator_pack("clinical"))
    enforcer = EpistemicEnforcer(
        validators=validators,
        max_revisions=0,
    )
    ctx = RoutingContext(
        workflow_id="post_discharge_previsit_brief",
        stakes=StakesLevel.HIGH,
        audience_role=AudienceRole.DOMAIN_EXPERT,
    )
    res = enforcer.enforce(context=ctx, evidence=evidence, candidate=naive_candidate, now=now)

    print("=== Scenario A (Ungoverned Authoritative Candidate) ===")
    print(naive_candidate.summary)
    print("\n=== Scenario B (Governed Register Control Layer Enforcement) ===")
    print(f"Selected Register:   {res.decision.register_id.value}")
    print(f"Epistemic Status:    {res.affordance.epistemic_status}")
    print(f"Display Mode:        {res.affordance.display_mode.value}")
    print(
        f"Conflict Banner:     {res.affordance.conflict_banner} (severity={res.affordance.conflict_severity})"
    )
    print(f"Checkpoint Required: {res.affordance.checkpoint_required}")
    print(
        f"Validation Passed:   {res.validation_report.passed} (issues={len(res.validation_report.issues)})"
    )
    for conflict in res.output.conflicts:
        print(f"  [CONFLICT] {conflict.summary}")
    for gap in res.output.data_gaps:
        print(f"  [DATA GAP] {gap.description}")
    for chk in res.affordance.checkpoints:
        print(f"  [CHECKPOINT] [ ] {chk.label}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="areg",
        description="Agent Register CLI — epistemic governance & provenance middleware.",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("version", help="Print agent-register version.")
    sub.add_parser("registers", help="List canonical enterprise agent registers.")
    sub.add_parser("demo-clinical", help="Run the synthetic Warfarin vs. Apixaban case study.")

    val_p = sub.add_parser(
        "validate", help="Validate candidate EpistemicOutput JSON against evidence."
    )
    val_p.add_argument(
        "--evidence", required=True, help="Path to JSON list of ToolEvidence objects."
    )
    val_p.add_argument("--output", required=True, help="Path to JSON EpistemicOutput object.")
    val_p.add_argument("--workflow-id", default="cli-validation")
    val_p.add_argument("--stakes", default="high", choices=["low", "medium", "high"])
    val_p.add_argument(
        "--audience",
        default="domain_expert",
        choices=["domain_expert", "early_career", "external_customer", "operations"],
    )
    val_p.add_argument(
        "--clinical",
        action="store_true",
        help="Enable pluggable clinical validator pack (requires agent-register-enterprise).",
    )
    val_p.add_argument(
        "--pack",
        action="append",
        default=[],
        help="Enable an installed domain validator pack by entry-point name (repeatable).",
    )

    args = parser.parse_args(argv)
    if args.command == "version":
        print(f"agent-register {__version__}")
        return 0
    if args.command == "registers":
        return _cmd_registers()
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "demo-clinical":
        return _cmd_demo_clinical()

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
