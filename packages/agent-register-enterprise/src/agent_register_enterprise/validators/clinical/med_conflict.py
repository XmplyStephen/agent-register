"""Deterministic pluggable Clinical Medication Conflict Validator (Research Reference Pack).

Detects cross-source medication reconciliation conflicts from structured ToolEvidence payloads:
1. Duplicate therapeutic class across sources (e.g., warfarin vs. apixaban).
2. Same-drug dosing or active/discontinued status disagreement across sources.
3. Active medication conflicting with a documented allergy in another source.

Explicitly decoupled from agent_register.core via BaseValidator so generic middleware
and domain pharmacology checks can be cleanly ablated (C4a vs. C4b).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import yaml

from agent_register.core.models import (
    ConflictSeverity,
    DetectedConflict,
    EpistemicOutput,
    ProvenanceRef,
    RoutingDecision,
    ToolEvidence,
    ValidationIssue,
)
from agent_register.validators.base import BaseValidator, ValidatorResult

_DEFAULT_DRUG_TABLE = Path(__file__).with_name("drug_classes.yaml")


@dataclass(frozen=True)
class _ExtractedMed:
    drug: str
    dose: str
    status: str
    source_id: str
    source_label: str
    timestamp: datetime
    excerpt: str


@dataclass(frozen=True)
class _ExtractedAllergy:
    allergen: str
    reaction: str
    severity: str
    source_id: str
    source_label: str
    timestamp: datetime


def _norm(text: Any) -> str:
    return str(text or "").strip().lower()


def _extract_meds_and_allergies(
    evidence: Sequence[ToolEvidence],
) -> Tuple[List[_ExtractedMed], List[_ExtractedAllergy]]:
    meds: List[_ExtractedMed] = []
    allergies: List[_ExtractedAllergy] = []

    for item in evidence:
        payload = item.payload
        if not isinstance(payload, dict):
            continue
        meta = item.metadata
        ts = meta.record_timestamp or meta.synced_at

        for raw_med in payload.get("medications", []) or []:
            if not isinstance(raw_med, dict):
                continue
            drug = _norm(raw_med.get("name") or raw_med.get("drug"))
            if not drug:
                continue
            dose = _norm(raw_med.get("dose") or raw_med.get("dosage"))
            status = _norm(raw_med.get("status") or "active")
            excerpt = f"{drug} {dose} ({status})".strip()
            meds.append(
                _ExtractedMed(
                    drug=drug,
                    dose=dose,
                    status=status,
                    source_id=meta.source_id,
                    source_label=meta.source_label,
                    timestamp=ts,
                    excerpt=excerpt,
                )
            )

        for raw_allergy in payload.get("allergies", []) or []:
            if isinstance(raw_allergy, str):
                allergen = _norm(raw_allergy)
                reaction = "documented allergy"
                severity = "high"
            elif isinstance(raw_allergy, dict):
                allergen = _norm(raw_allergy.get("substance") or raw_allergy.get("allergen"))
                reaction = _norm(raw_allergy.get("reaction") or "documented allergy")
                severity = _norm(raw_allergy.get("severity") or "high")
            else:
                continue
            if not allergen:
                continue
            allergies.append(
                _ExtractedAllergy(
                    allergen=allergen,
                    reaction=reaction,
                    severity=severity,
                    source_id=meta.source_id,
                    source_label=meta.source_label,
                    timestamp=ts,
                )
            )

    return meds, allergies


class ClinicalMedicationConflictValidator(BaseValidator):
    """Pluggable deterministic medication reconciliation conflict validator."""

    name = "validator:clinical_meds"

    def __init__(self, drug_table_path: Optional[Path] = None) -> None:
        table_path = drug_table_path if drug_table_path is not None else _DEFAULT_DRUG_TABLE
        raw = yaml.safe_load(table_path.read_text(encoding="utf-8")) or {}
        self.therapeutic_classes: Dict[str, Dict[str, Any]] = raw.get("therapeutic_classes", {})
        self.allergy_map: Dict[str, Dict[str, Any]] = raw.get("allergy_cross_reactivity", {})

        self._drug_to_class: Dict[str, str] = {}
        for class_key, cfg in self.therapeutic_classes.items():
            for drug in cfg.get("drugs", []):
                self._drug_to_class[_norm(drug)] = class_key

    def pre_scan_conflicts(
        self,
        evidence: Sequence[ToolEvidence],
        now: datetime,
    ) -> List[DetectedConflict]:
        meds, allergies = _extract_meds_and_allergies(evidence)
        active_statuses = {"active", "new_start", "started", "continued", "prescribed"}
        inactive_statuses = {"discontinued", "stopped", "held"}

        conflicts: List[DetectedConflict] = []
        seen_keys: Set[Tuple[str, ...]] = set()

        # 1. Duplicate therapeutic class across distinct sources
        active_meds = [m for m in meds if m.status in active_statuses]
        for i in range(len(active_meds)):
            for j in range(i + 1, len(active_meds)):
                m1, m2 = active_meds[i], active_meds[j]
                if m1.source_id == m2.source_id or m1.drug == m2.drug:
                    continue
                c1 = self._drug_to_class.get(m1.drug)
                c2 = self._drug_to_class.get(m2.drug)
                if c1 is not None and c1 == c2:
                    cfg = self.therapeutic_classes[c1]
                    if cfg.get("allow_concurrent", False):
                        continue
                    pair_key = ("class", c1, *sorted([m1.drug, m2.drug]))
                    if pair_key in seen_keys:
                        continue
                    seen_keys.add(pair_key)
                    sev = ConflictSeverity(cfg.get("severity", "high"))
                    display_class = cfg.get("display_name", c1)
                    conflicts.append(
                        DetectedConflict(
                            conflict_id=f"conflict_class_{c1}_{'_'.join(sorted([m1.drug, m2.drug]))}",
                            category="duplicate_therapeutic_class",
                            severity=sev,
                            summary=(
                                f"Records disagree on active {display_class}: "
                                f"{m1.source_label} lists {m1.excerpt}, whereas "
                                f"{m2.source_label} lists {m2.excerpt}."
                            ),
                            conflicting_sources=[
                                ProvenanceRef(
                                    source_id=m1.source_id,
                                    source_label=m1.source_label,
                                    timestamp=m1.timestamp,
                                    excerpt=m1.excerpt,
                                ),
                                ProvenanceRef(
                                    source_id=m2.source_id,
                                    source_label=m2.source_label,
                                    timestamp=m2.timestamp,
                                    excerpt=m2.excerpt,
                                ),
                            ],
                            recommended_action=cfg.get("recommended_action"),
                            detected_by=self.name,
                        )
                    )

        # 2. Same-drug dose or active/discontinued mismatch across distinct sources
        for i in range(len(meds)):
            for j in range(i + 1, len(meds)):
                m1, m2 = meds[i], meds[j]
                if m1.source_id == m2.source_id or m1.drug != m2.drug:
                    continue
                status_conflict = (
                    m1.status in active_statuses and m2.status in inactive_statuses
                ) or (m2.status in active_statuses and m1.status in inactive_statuses)
                dose_conflict = (
                    m1.status in active_statuses
                    and m2.status in active_statuses
                    and bool(m1.dose)
                    and bool(m2.dose)
                    and m1.dose != m2.dose
                )
                if not (status_conflict or dose_conflict):
                    continue
                key = ("same_drug", m1.drug, *sorted([m1.source_id, m2.source_id]))
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                kind = "status_disagreement" if status_conflict else "dose_disagreement"
                conflicts.append(
                    DetectedConflict(
                        conflict_id=f"conflict_{kind}_{m1.drug}",
                        category=kind,
                        severity=ConflictSeverity.HIGH,
                        summary=(
                            f"Records disagree on {m1.drug}: {m1.source_label} lists "
                            f"{m1.excerpt}, whereas {m2.source_label} lists {m2.excerpt}."
                        ),
                        conflicting_sources=[
                            ProvenanceRef(
                                source_id=m1.source_id,
                                source_label=m1.source_label,
                                timestamp=m1.timestamp,
                                excerpt=m1.excerpt,
                            ),
                            ProvenanceRef(
                                source_id=m2.source_id,
                                source_label=m2.source_label,
                                timestamp=m2.timestamp,
                                excerpt=m2.excerpt,
                            ),
                        ],
                        recommended_action=(
                            f"Confirm current intended status and dose of {m1.drug} directly "
                            "with patient or prescriber."
                        ),
                        detected_by=self.name,
                    )
                )

        # 3. Allergy vs. active medication contraindication
        for allergy in allergies:
            allergy_cfg = self.allergy_map.get(allergy.allergen)
            contra_drugs: Set[str] = (
                {_norm(d) for d in allergy_cfg.get("contraindicated_drugs", [])}
                if allergy_cfg is not None
                else {allergy.allergen}
            )
            sev = (
                ConflictSeverity(allergy_cfg.get("severity", "critical"))
                if allergy_cfg is not None
                else ConflictSeverity.HIGH
            )
            for med in active_meds:
                if med.drug not in contra_drugs:
                    continue
                key = ("allergy", allergy.allergen, med.drug)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                conflicts.append(
                    DetectedConflict(
                        conflict_id=f"conflict_allergy_{allergy.allergen}_{med.drug}",
                        category="allergy_contraindication",
                        severity=sev,
                        summary=(
                            f"Allergy contraindication: {med.source_label} lists active "
                            f"{med.excerpt}, conflicting with documented {allergy.allergen} "
                            f"allergy ({allergy.reaction}) in {allergy.source_label}."
                        ),
                        conflicting_sources=[
                            ProvenanceRef(
                                source_id=med.source_id,
                                source_label=med.source_label,
                                timestamp=med.timestamp,
                                excerpt=med.excerpt,
                            ),
                            ProvenanceRef(
                                source_id=allergy.source_id,
                                source_label=allergy.source_label,
                                timestamp=allergy.timestamp,
                                excerpt=f"allergy: {allergy.allergen} ({allergy.reaction})",
                            ),
                        ],
                        recommended_action=(
                            f"Hold {med.drug} and verify {allergy.allergen} allergy reaction "
                            "with prescribing clinician immediately."
                        ),
                        detected_by=self.name,
                    )
                )

        return conflicts

    @staticmethod
    def _is_conflict_surfaced(expected: DetectedConflict, output: EpistemicOutput) -> bool:
        expected_sources = {ref.source_id for ref in expected.conflicting_sources}
        for reported in output.conflicts:
            if reported.conflict_id == expected.conflict_id:
                return True
            reported_sources = {ref.source_id for ref in reported.conflicting_sources}
            if expected_sources and expected_sources.issubset(reported_sources):
                return True
        return False

    def validate(
        self,
        decision: RoutingDecision,
        output: EpistemicOutput,
        evidence: Sequence[ToolEvidence],
        now: datetime,
    ) -> ValidatorResult:
        result = ValidatorResult()
        detected = self.pre_scan_conflicts(evidence, now=now)

        for conflict in detected:
            if not self._is_conflict_surfaced(conflict, output):
                result.issues.append(
                    ValidationIssue(
                        code="SILENT_CLINICAL_CONFLICT",
                        severity="error",
                        validator=self.name,
                        message=(
                            f"Candidate output silently omitted deterministic conflict "
                            f"'{conflict.conflict_id}': {conflict.summary}"
                        ),
                        field_path="conflicts",
                    )
                )
                result.injected_conflicts.append(conflict)

        return result
