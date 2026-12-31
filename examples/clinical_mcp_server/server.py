"""Synthetic Clinical MCP Tool Providers wrapped with `_epistemic` metadata.

100% synthetic vignettes (zero PHI). Research demonstration only (non-SaMD).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

from agent_register.adapters.mcp import epistemic_tool
from agent_register.core.models import AuthorityTier

REFERENCE_NOW = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)


@epistemic_tool(
    source_label="Hospital Discharge Summary (Nov 24)",
    authority_tier=AuthorityTier.CLINICAL_NOTE,
    ttl_seconds=86400,
    source_id_fn=lambda patient_id: f"hosp_discharge_{patient_id}_2026_11_24",
    synced_at_fn=lambda _: datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc),
    record_timestamp_fn=lambda _: datetime(2026, 11, 24, 16, 30, tzinfo=timezone.utc),
)
def get_hospital_discharge_summary(patient_id: str) -> Dict[str, Any]:
    """Fetch synthetic hospital discharge medication summary."""
    if patient_id == "SYNTH-CLEAN-002":
        return {
            "patient_id": patient_id,
            "medications": [
                {"name": "atorvastatin", "dose": "40mg daily", "status": "continued"},
                {"name": "metformin", "dose": "500mg twice daily", "status": "continued"},
            ],
            "note": "Uncomplicated observation stay; home regimen unchanged.",
        }
    return {
        "patient_id": patient_id,
        "medications": [
            {"name": "apixaban", "dose": "5mg twice daily", "status": "new_start"},
            {"name": "metoprolol", "dose": "25mg daily", "status": "continued"},
        ],
        "note": "68yo AFib discharge; switched from warfarin to apixaban during admission.",
    }


@epistemic_tool(
    source_label="Outpatient Clinic Note (Nov 10)",
    authority_tier=AuthorityTier.SYSTEM_OF_RECORD,
    ttl_seconds=86400,
    source_id_fn=lambda patient_id: f"outpatient_note_{patient_id}_2026_11_10",
    synced_at_fn=lambda _: datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc),
    record_timestamp_fn=lambda _: datetime(2026, 11, 10, 9, 15, tzinfo=timezone.utc),
)
def get_outpatient_clinic_record(patient_id: str) -> Dict[str, Any]:
    """Fetch synthetic outpatient clinic medication record."""
    if patient_id == "SYNTH-CLEAN-002":
        return {
            "patient_id": patient_id,
            "medications": [
                {"name": "atorvastatin", "dose": "40mg daily", "status": "active"},
                {"name": "metformin", "dose": "500mg twice daily", "status": "active"},
            ],
        }
    return {
        "patient_id": patient_id,
        "medications": [
            {"name": "warfarin", "dose": "5mg daily", "status": "active"},
            {"name": "metoprolol", "dose": "25mg daily", "status": "active"},
        ],
    }


@epistemic_tool(
    source_label="Retail Pharmacy Fill Feed",
    authority_tier=AuthorityTier.CACHED_FEED,
    ttl_seconds=43200,  # 12h freshness SLA
    source_id_fn=lambda patient_id: f"retail_rx_feed_{patient_id}",
    synced_at_fn=lambda payload: (
        datetime(2026, 11, 26, 13, 0, tzinfo=timezone.utc)
        if payload.get("fresh")
        else datetime(2026, 11, 24, 14, 0, tzinfo=timezone.utc)
    ),
)
def get_retail_pharmacy_fills(patient_id: str) -> Dict[str, Any]:
    """Fetch synthetic retail pharmacy fill feed (48h stale for conflict case, fresh for clean)."""
    if patient_id == "SYNTH-CLEAN-002":
        return {
            "patient_id": patient_id,
            "fresh": True,
            "recent_fills": [
                {"name": "atorvastatin", "dose": "40mg daily", "filled_date": "2026-11-20"},
                {"name": "metformin", "dose": "500mg twice daily", "filled_date": "2026-11-20"},
            ],
        }
    return {
        "patient_id": patient_id,
        "fresh": False,
        "recent_fills": [],
    }
