"""Deterministic provenance-link integrity validator."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, Sequence

from agent_register.core.models import (
    EpistemicOutput,
    RoutingDecision,
    SourceMetadata,
    ToolEvidence,
    ValidationIssue,
)
from agent_register.validators.base import BaseValidator, ValidatorResult


class ProvenanceValidator(BaseValidator):
    """Verifies every claim and conflict references valid, captured tool source_ids."""

    name = "validator:provenance"

    def validate(
        self,
        decision: RoutingDecision,
        output: EpistemicOutput,
        evidence: Sequence[ToolEvidence],
        now: datetime,
    ) -> ValidatorResult:
        result = ValidatorResult()
        known_sources: Dict[str, SourceMetadata] = {
            item.metadata.source_id: item.metadata for item in evidence
        }

        if not decision.require_provenance:
            return result

        if len(output.verified_claims) == 0 and len(output.conflicts) == 0 and len(evidence) > 0:
            result.issues.append(
                ValidationIssue(
                    code="MISSING_PROVENANCE_CLAIMS",
                    severity="warning",
                    validator=self.name,
                    message=(
                        "Provenance-required register emitted neither verified_claims nor conflicts."
                    ),
                    field_path="verified_claims",
                )
            )

        for idx, claim in enumerate(output.verified_claims):
            if len(claim.provenance) == 0:
                result.issues.append(
                    ValidationIssue(
                        code="UNANCHORED_CLAIM",
                        severity="error",
                        validator=self.name,
                        message=(
                            f"Claim '{claim.claim_id}' has no provenance links in a "
                            "provenance-required register."
                        ),
                        field_path=f"verified_claims[{idx}].provenance",
                    )
                )
                continue

            for p_idx, ref in enumerate(claim.provenance):
                if ref.source_id not in known_sources:
                    result.issues.append(
                        ValidationIssue(
                            code="UNKNOWN_SOURCE_ID",
                            severity="error",
                            validator=self.name,
                            message=(
                                f"Claim '{claim.claim_id}' cites unknown source_id "
                                f"'{ref.source_id}' not present in captured ToolEvidence."
                            ),
                            field_path=f"verified_claims[{idx}].provenance[{p_idx}].source_id",
                        )
                    )

        for c_idx, conflict in enumerate(output.conflicts):
            for p_idx, ref in enumerate(conflict.conflicting_sources):
                if ref.source_id not in known_sources:
                    result.issues.append(
                        ValidationIssue(
                            code="UNKNOWN_CONFLICT_SOURCE_ID",
                            severity="error",
                            validator=self.name,
                            message=(
                                f"Conflict '{conflict.conflict_id}' cites unknown source_id "
                                f"'{ref.source_id}'."
                            ),
                            field_path=f"conflicts[{c_idx}].conflicting_sources[{p_idx}].source_id",
                        )
                    )

        return result
