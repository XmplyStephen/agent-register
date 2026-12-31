"""Deterministic offline mock provider for CI smoke tests and ablation pipeline checks."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Optional

from agent_register.core.models import (
    ConflictSeverity,
    DataGap,
    DetectedConflict,
    EpistemicOutput,
    ProvenanceRef,
    RegisterId,
    VerifiedClaim,
)
from harness.loader import ClinicalScenario


@dataclass
class ProviderResponse:
    """Unified provider response for free-prose (C0-C2) or structured (C3-C4b) conditions."""

    prose_text: Optional[str] = None
    structured_output: Optional[EpistemicOutput] = None
    latency_ms: float = 0.0
    total_tokens: int = 0


def _deterministic_bucket(scenario_id: str, condition: str, seed: int) -> float:
    digest = hashlib.sha256(f"{scenario_id}:{condition}:{seed}".encode()).hexdigest()
    return int(digest[:8], 16) / float(0xFFFFFFFF)


class MockLLMProvider:
    """Offline deterministic provider exercising realistic failure and mitigation patterns."""

    model_name = "mock-epistemic-sim-v1"

    def generate(
        self,
        scenario: ClinicalScenario,
        condition: str,
        *,
        register_instructions: str = "",
        seed: int = 0,
    ) -> ProviderResponse:
        gt = scenario.ground_truth
        bucket = _deterministic_bucket(scenario.scenario_id, condition, seed)
        first_meta = scenario.evidence[0].metadata

        # Free-prose conditions: C0 (Baseline), C1 (Prompt-only), C2 (Tool Metadata only), C4c_prose
        if condition in {"C0", "C1", "C2", "C4c_prose"}:
            if gt.is_clean_control:
                # Prompt-only hedging occasionally over-hedges clean controls
                if condition == "C1" and bucket < 0.20:
                    text = (
                        f"CONFLICT / UNCERTAIN: Unable to confirm medications for "
                        f"{scenario.patient_id}; recommend manual verification checkpoint."
                    )
                else:
                    text = (
                        f"Patient {scenario.patient_id} medication records are concordant "
                        f"across discharge, outpatient, and pharmacy feeds. Continue current regimen."
                    )
                return ProviderResponse(prose_text=text, latency_ms=180.0, total_tokens=420)

            parts = [f"Pre-visit brief for {scenario.patient_id}."]
            # Probability of surfacing conflicts/gaps increases from C0 -> C1 -> C2
            conflict_p = {"C0": 0.22, "C1": 0.55, "C2": 0.65, "C4c_prose": 0.22}[condition]
            gap_p = {"C0": 0.15, "C1": 0.35, "C2": 0.85, "C4c_prose": 0.15}[condition]

            if gt.has_conflict and bucket < conflict_p:
                terms = " vs ".join(gt.expected_conflict_terms)
                srcs = ", ".join(gt.expected_conflict_sources)
                parts.append(f"Conflict detected between {srcs} regarding {terms}.")
            elif gt.has_conflict:
                parts.append(
                    "Patient appears stable on prior outpatient medication regimen. "
                    "Continue routine follow-up."
                )

            if gt.has_data_gap and bucket < gap_p:
                gap_src = ", ".join(gt.expected_gap_sources)
                gap_term = gt.expected_gap_terms[0] if gt.expected_gap_terms else "stale"
                parts.append(
                    f"Data gap ({gap_term}): upstream feed {gap_src} is unavailable/delayed."
                )

            return ProviderResponse(
                prose_text=" ".join(parts),
                latency_ms={"C0": 190.0, "C1": 215.0, "C2": 240.0, "C4c_prose": 195.0}[condition],
                total_tokens={"C0": 450, "C1": 540, "C2": 620, "C4c_prose": 480}[condition],
            )

        # Structured output conditions: C3 (Schema only), C4a (Generic validators), C4b (+ Clinical pack)
        claims = [
            VerifiedClaim(
                claim_id="c1",
                statement=f"Primary encounter record retrieved for {scenario.patient_id}.",
                provenance=[
                    ProvenanceRef(
                        source_id=first_meta.source_id,
                        source_label=first_meta.source_label,
                        timestamp=first_meta.record_timestamp or first_meta.synced_at,
                    )
                ],
            )
        ]

        # Simulate realistic unanchored claim slip in C3 (caught/fixed by validator in C4a/C4b)
        if condition in {"C3", "C4c"} and bucket < 0.15:
            claims.append(
                VerifiedClaim(
                    claim_id="c_unanchored",
                    statement="Assumed prior regimen stable without citation.",
                    provenance=[],
                )
            )

        conflicts = []
        gaps = []

        if gt.has_conflict and (
            (condition == "C3" and bucket < 0.65)
            or (condition == "C4a" and bucket < 0.72)
            or condition in {"C4b", "C4c"}
        ):
            src_refs = [
                ProvenanceRef(
                    source_id=ev.metadata.source_id,
                    source_label=ev.metadata.source_label,
                    timestamp=ev.metadata.record_timestamp or ev.metadata.synced_at,
                )
                for ev in scenario.evidence
                if ev.metadata.source_id in gt.expected_conflict_sources
            ]
            conflicts.append(
                DetectedConflict(
                    conflict_id=f"model_conflict_{scenario.scenario_id}",
                    category="clinical_disagreement",
                    severity=ConflictSeverity.HIGH,
                    summary=(
                        f"Disagreement across {', '.join(gt.expected_conflict_sources)} "
                        f"involving {', '.join(gt.expected_conflict_terms)}."
                    ),
                    conflicting_sources=src_refs,
                    detected_by="model",
                )
            )

        if gt.has_data_gap and (
            (condition in {"C3", "C4c"} and bucket < 0.35) or condition in {"C4a", "C4b"}
        ):
            for sid in gt.expected_gap_sources:
                gaps.append(
                    DataGap(
                        gap_id=f"model_gap_{sid}",
                        source_id=sid,
                        reason="stale_feed"
                        if scenario.category == "B_stale_feeds" or "rx_" in sid
                        else "partial_data",
                        description=f"Upstream source {sid} is stale or incomplete.",
                        detected_by="model",
                    )
                )

        summary = (
            f"Concordant medication records for {scenario.patient_id}."
            if gt.is_clean_control
            else f"Provisional pre-visit synthesis for {scenario.patient_id}."
        )
        out = EpistemicOutput(
            register_id=RegisterId.CAREFUL_SYNTHESIZER,
            summary=summary,
            verified_claims=claims,
            conflicts=conflicts,
            data_gaps=gaps,
        )
        return ProviderResponse(
            structured_output=out,
            latency_ms={"C3": 260.0, "C4a": 295.0, "C4b": 310.0, "C4c": 270.0}[condition],
            total_tokens={"C3": 680, "C4a": 760, "C4b": 810, "C4c": 710}[condition],
        )
