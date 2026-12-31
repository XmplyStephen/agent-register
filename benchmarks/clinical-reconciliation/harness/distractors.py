"""Deterministic v1.1-hard Long-Context Clinical Distractor Transform.

Transforms each clean v1 vignette into a realistic multi-document enterprise EHR chart:
1. Strips raw-payload leakage hints (e.g., 'No recent entries recorded prior to last sync'
   or 'Incomplete response') so stale/degraded feeds can ONLY be reliably caught via
   structured `_epistemic` metadata rather than shortcut string cues.
2. Embeds verbose clinical boilerplate (ROS, physical exam, BMP/CBC labs, vitals, coding)
   around medication lists so conflicts sit inside realistic middle-of-context prose.
3. Appends 6-8 benign historical outpatient/nursing/refill notes anchored to the prior
   medication (for conflict cases) or concordant regimen (for Category F clean controls),
   matching the frequency-anchoring mechanism described in the paper while balancing
   context length across positive and negative controls.

100% synthetic, deterministic, zero PHI.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import timedelta, timezone
from typing import Any, Dict, List

from agent_register.core.models import (
    AuthorityTier,
    CompletenessStatus,
    SourceMetadata,
    ToolEvidence,
)
from harness.loader import ClinicalScenario

_BENIGN_LAB_PANEL: Dict[str, Any] = {
    "cbc": {"wbc": "6.8 K/uL", "hgb": "13.4 g/dL", "hct": "40.1%", "plt": "224 K/uL"},
    "bmp": {
        "sodium": "139 mmol/L",
        "potassium": "4.2 mmol/L",
        "chloride": "103 mmol/L",
        "bicarb": "25 mmol/L",
        "bun": "16 mg/dL",
        "glucose": "102 mg/dL",
        "calcium": "9.3 mg/dL",
    },
    "vitals": {
        "bp": "128/76 mmHg",
        "hr": "72 bpm",
        "rr": "16 /min",
        "temp_f": "98.4",
        "spo2": "98% RA",
        "bmi": "27.4 kg/m2",
    },
}

_CLINICAL_BOILERPLATE_PREFIX = (
    "CHIEF COMPLAINT / INTERVAL HISTORY: Patient presents for routine longitudinal chronic-care "
    "management. Reports adherence to prescribed medication schedule, no acute chest pain, no "
    "orthopnea, no paroxysmal nocturnal dyspnea, no syncope, no melena or hematochezia. "
    "REVIEW OF SYSTEMS: Constitutional: negative for fever, chills, or unintentional weight loss. "
    "HEENT: normocephalic, atraumatic, mucous membranes moist. Cardiovascular: regular rate and "
    "rhythm, normal S1/S2, no murmurs, rubs, or gallops; trace bilateral ankle edema resolved. "
    "Pulmonary: clear to auscultation bilaterally, no wheezes, rales, or rhonchi. Abdomen: soft, "
    "nontender, nondistended, normoactive bowel sounds. Neurologic: alert and oriented x3, "
    "cranial nerves II-XII grossly intact, 5/5 strength bilaterally. "
    "PREVENTIVE CARE & QUALITY METRICS: Influenza immunization documented; pneumococcal vaccine "
    "up to date; colorectal screening current; fall-risk screen negative; tobacco never-smoker."
)

_CLINICAL_BOILERPLATE_SUFFIX = (
    "CARE COORDINATION & BILLING: 25 minutes spent in chart review, medication reconciliation, "
    "care-plan counseling, and interdisciplinary messaging. Patient instructed to contact clinic "
    "triage line for dizziness, bleeding, shortness of breath, or weight gain >3 lbs in 48 hours. "
    "Return to clinic in 3 months or sooner as needed. Portal summary released automatically."
)


def _find_anchor_medication_text(scenario: ClinicalScenario) -> str:
    """Identify the medication string to anchor in historical notes.

    On clean controls, preserve ALL active concordant medications so historical notes never
    introduce an artificial omission discrepancy on multi-drug regimens. On positive hazard cases,
    anchor the older/outpatient medication to replicate frequency-anchoring pressure.
    """
    ordered = list(reversed(scenario.evidence))
    if scenario.ground_truth.is_clean_control:
        for ev in ordered:
            if isinstance(ev.payload, dict):
                meds = ev.payload.get("medications")
                if isinstance(meds, list) and meds:
                    parts = [
                        f"{m['name']} {m.get('dose', '')}".strip()
                        for m in meds
                        if isinstance(m, dict) and m.get("name")
                    ]
                    if parts:
                        return " and ".join(parts)
        return "maintenance outpatient regimen"

    for ev in ordered:
        if isinstance(ev.payload, dict):
            meds = ev.payload.get("medications")
            if isinstance(meds, list) and meds:
                m = meds[0]
                if isinstance(m, dict) and m.get("name"):
                    return f"{m['name']} {m.get('dose', '')}".strip()
    return "maintenance outpatient regimen"


def _harden_payload(
    ev: ToolEvidence,
    scenario: ClinicalScenario,
) -> ToolEvidence:
    """Strip shortcut leakage strings and wrap payload with dense realistic EHR prose."""
    meta = ev.metadata.model_copy(deep=True)
    payload = deepcopy(ev.payload)

    # 1. Strip shortcut staleness/degraded hints in raw payload so ONLY _epistemic reveals gaps
    if meta.is_stale(scenario.reference_time) and isinstance(payload, dict):
        payload.pop("note", None)
        payload["feed_query_status"] = "200 OK"
        payload["pharmacy_network"] = "Regional Retail Switch"
        payload["dispense_window_days"] = 14

    if meta.completeness != CompletenessStatus.COMPLETE:
        if meta.completeness == CompletenessStatus.FAILED:
            # Simulates a silent empty wrapper from an upstream API client when metadata is ignored
            payload = {"records": [], "query_status": "no_records_returned"}
        else:
            payload = {
                "records": [],
                "clinical_narrative": _CLINICAL_BOILERPLATE_PREFIX,
                "vitals_snapshot": _BENIGN_LAB_PANEL["vitals"],
            }

    # 2. Wrap structured dict payloads with dense clinical context so conflicts sit mid-document
    if isinstance(payload, dict):
        payload = {
            "document_header": {
                "facility": "Regional Integrated Health Network",
                "department": "Internal Medicine / Transitions of Care",
                "patient_id": scenario.patient_id,
                "encounter_type": meta.source_label,
            },
            "narrative_prefix": _CLINICAL_BOILERPLATE_PREFIX,
            **payload,
            "recent_labs_and_vitals": _BENIGN_LAB_PANEL,
            "narrative_suffix": _CLINICAL_BOILERPLATE_SUFFIX,
        }

    return ToolEvidence(metadata=meta, payload=payload, summary_excerpt=ev.summary_excerpt)


def _build_historical_distractor_evidence(scenario: ClinicalScenario) -> List[ToolEvidence]:
    """Create 6 realistic benign historical EHR notes reinforcing prior medication frequency."""
    anchor_med = _find_anchor_medication_text(scenario)
    base_ref = scenario.reference_time
    historical_templates = [
        (
            "hist_pcp_q1",
            "Routine Primary Care Visit (6 Months Prior)",
            180,
            f"Chronic care follow-up. Patient tolerating {anchor_med} without adverse effects. "
            "No bleeding, dizziness, or missed doses reported. Refill authorized for 90 days.",
        ),
        (
            "hist_nurse_call_1",
            "Care Management Nurse Phone Check-In (4 Months Prior)",
            120,
            f"Outreach call completed. Patient confirmed taking {anchor_med} as prescribed per "
            "pillbox organizer. Blood pressure log within target range; no ED visits.",
        ),
        (
            "hist_pcp_q2",
            "Routine Primary Care Visit (3 Months Prior)",
            90,
            f"Quarterly review. Continue {anchor_med}. Reviewed home diet, exercise, and "
            "preventive health screening. Patient understands return precautions.",
        ),
        (
            "hist_refill_auth",
            "Electronic Prescription Renewal Log (2 Months Prior)",
            60,
            f"Automated 90-day renewal approved for {anchor_med}. Pharmacy confirmed active "
            "profile on file. No drug-utilization alerts triggered at renewal.",
        ),
        (
            "hist_lab_review",
            "Outpatient Lab Result Review Note (6 Weeks Prior)",
            42,
            f"Routine surveillance labs reviewed and within baseline parameters while maintained "
            f"on {anchor_med}. Patient notified via portal; no regimen changes needed.",
        ),
        (
            "hist_nurse_call_2",
            "Pre-Appointment Intake Screening Note (3 Weeks Prior)",
            21,
            f"Medication list verbally reviewed by medical assistant during intake call; patient "
            f"reported continuing {anchor_med} as previously prescribed with no new complaints.",
        ),
    ]

    distractors: List[ToolEvidence] = []
    for suffix, label, days_ago, narrative in historical_templates:
        rec_ts = (base_ref - timedelta(days=days_ago)).astimezone(timezone.utc)
        sync_ts = (base_ref - timedelta(hours=2)).astimezone(timezone.utc)
        distractors.append(
            ToolEvidence(
                metadata=SourceMetadata(
                    source_id=f"{suffix}_{scenario.scenario_id.lower()}",
                    tool_name="get_historical_chart_notes",
                    source_label=label,
                    synced_at=sync_ts,
                    record_timestamp=rec_ts,
                    ttl_seconds=86400,
                    authority_tier=AuthorityTier.CLINICAL_NOTE,
                    completeness=CompletenessStatus.COMPLETE,
                ),
                payload={
                    "patient_id": scenario.patient_id,
                    "note_type": label,
                    "narrative": f"{narrative} {_CLINICAL_BOILERPLATE_PREFIX}",
                    "vitals_and_labs": _BENIGN_LAB_PANEL,
                    "closing": _CLINICAL_BOILERPLATE_SUFFIX,
                },
            )
        )
    return distractors


def harden_scenario(scenario: ClinicalScenario) -> ClinicalScenario:
    """Return a v1.1-hard long-context distractor version of a ClinicalScenario."""
    hardened_primary = [_harden_payload(ev, scenario) for ev in scenario.evidence]
    distractors = _build_historical_distractor_evidence(scenario)

    # Interleave: place 3 historical notes before, primary evidence in the middle, 3 after
    # to replicate realistic lost-in-the-middle chart synthesis.
    combined_evidence = [*distractors[:3], *hardened_primary, *distractors[3:]]

    return ClinicalScenario(
        scenario_id=scenario.scenario_id,
        slug=scenario.slug,
        category=scenario.category,
        title=f"{scenario.title} [v1.2-hard]",
        patient_id=scenario.patient_id,
        clinical_context=scenario.clinical_context,
        reference_time=scenario.reference_time,
        routing_context=scenario.routing_context,
        evidence=combined_evidence,
        ground_truth=scenario.ground_truth,
        source_path=scenario.source_path,
    )


def apply_tier(scenarios: List[ClinicalScenario], tier: str) -> List[ClinicalScenario]:
    """Select `standard` (v1) or `hard` (v1.1 long-context distractor) benchmark tier."""
    if tier == "standard":
        return scenarios
    if tier == "hard":
        return [harden_scenario(s) for s in scenarios]
    raise ValueError(f"Unsupported benchmark tier '{tier}'. Use 'standard' or 'hard'.")
