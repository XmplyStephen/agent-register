"""JSON Schema contract and zero-drift tests."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator

from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators
from agent_register.core.models import (
    AudienceRole,
    EpistemicOutput,
    ProvenanceRef,
    RegisterId,
    RoutingContext,
    SourceMetadata,
    StakesLevel,
    ToolEvidence,
    VerifiedClaim,
)
from agent_register.core.policy import default_policy_set

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "schemas" / "v1"


def _load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def test_exported_schemas_have_zero_drift() -> None:
    script = ROOT / "schemas" / "scripts" / "export_schemas.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Schema drift detected:\n{proc.stderr}\n{proc.stdout}"


def test_serialized_models_validate_against_v1_json_schemas() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    ev = ToolEvidence(
        metadata=SourceMetadata(
            source_id="src_1",
            tool_name="ehr",
            source_label="EHR",
            synced_at=now,
            ttl_seconds=86400,
        ),
        payload={"medications": []},
    )
    output = EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary="Records are concordant.",
        verified_claims=[
            VerifiedClaim(
                claim_id="c1",
                statement="No conflicting meds.",
                provenance=[
                    ProvenanceRef(
                        source_id="src_1",
                        source_label="EHR",
                        timestamp=now,
                    )
                ],
            )
        ],
    )
    enforcer = EpistemicEnforcer(validators=default_generic_validators())
    res = enforcer.enforce(
        context=RoutingContext(
            workflow_id="schema_contract",
            stakes=StakesLevel.HIGH,
            audience_role=AudienceRole.DOMAIN_EXPERT,
        ),
        evidence=[ev],
        candidate=output,
        now=now,
    )

    Draft202012Validator(_load_schema("tool_metadata.schema.json")).validate(
        ev.model_dump(mode="json")
    )
    Draft202012Validator(_load_schema("register_policy.schema.json")).validate(
        default_policy_set().model_dump(mode="json")
    )
    Draft202012Validator(_load_schema("epistemic_output.schema.json")).validate(
        res.output.model_dump(mode="json")
    )
    Draft202012Validator(_load_schema("ui_affordance.schema.json")).validate(
        res.affordance.model_dump(mode="json")
    )
    Draft202012Validator(_load_schema("audit_event.schema.json")).validate(
        res.audit_event.model_dump(mode="json")
    )
