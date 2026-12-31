"""OpenTelemetry epistemic audit log exporter."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from agent_register.core.models import EpistemicAuditEvent
from agent_register.core.telemetry import AuditLogger

try:
    from opentelemetry import trace as otel_trace
except ImportError:  # pragma: no cover - optional extra
    otel_trace = None  # type: ignore[assignment]


def audit_event_to_span_attributes(event: EpistemicAuditEvent) -> Dict[str, Any]:
    """Flatten an EpistemicAuditEvent into OpenTelemetry-safe primitive attributes."""
    attrs: Dict[str, Any] = {
        "agent_register.schema_version": event.schema_version,
        "agent_register.event_id": event.event_id,
        "agent_register.workflow_id": event.workflow_id,
        "agent_register.stakes": event.stakes.value,
        "agent_register.audience_role": event.audience_role.value,
        "agent_register.ambiguity": event.ambiguity.value,
        "agent_register.register_id": event.selected_register.value,
        "agent_register.epistemic_status": event.epistemic_status,
        "agent_register.validation_passed": event.validation_passed,
        "agent_register.retry_count": event.retry_count,
        "agent_register.conflict_count": event.conflict_count,
        "agent_register.data_gap_count": event.data_gap_count,
        "agent_register.unanchored_claim_count": event.unanchored_claim_count,
        "agent_register.checkpoint_required": event.checkpoint_required,
        "agent_register.source_count": len(event.source_metadata),
    }
    if event.review_telemetry is not None:
        attrs["agent_register.review_duration_ms"] = event.review_telemetry.review_duration_ms
        attrs["agent_register.assumptions_edited"] = event.review_telemetry.assumptions_edited
        attrs["agent_register.override_applied"] = event.review_telemetry.override_applied
        attrs["agent_register.suspected_rubber_stamp"] = (
            event.review_telemetry.suspected_rubber_stamp
        )
    return attrs


class OpenTelemetryAuditExporter:
    """Exports EpistemicAuditEvent records as OpenTelemetry spans and structured events."""

    def __init__(
        self,
        tracer: Optional[Any] = None,
        tracer_name: str = "agent_register.epistemic",
    ) -> None:
        if tracer is not None:
            self._tracer = tracer
        elif otel_trace is not None:
            self._tracer = otel_trace.get_tracer(tracer_name)
        else:
            raise RuntimeError(
                "opentelemetry-api is not installed. Install with: pip install 'agent-register[otel]'"
            )

    def export(self, event: EpistemicAuditEvent) -> None:
        """Emit an OpenTelemetry span carrying epistemic attributes and full JSON audit event."""
        attrs = audit_event_to_span_attributes(event)
        with self._tracer.start_as_current_span("agent_register.epistemic_check") as span:
            for key, value in attrs.items():
                span.set_attribute(key, value)
            span.add_event(
                "agent_register.audit_event",
                attributes={"payload_json": event.model_dump_json()},
            )


class OtelAuditLogger(AuditLogger):
    """AuditLogger subclass that mirrors every recorded event to OpenTelemetry."""

    def __init__(
        self,
        exporter: Optional[OpenTelemetryAuditExporter] = None,
        jsonl_path: Optional[Path] = None,
    ) -> None:
        super().__init__(jsonl_path=jsonl_path)
        self.exporter = exporter if exporter is not None else OpenTelemetryAuditExporter()

    def record(self, event: EpistemicAuditEvent) -> None:
        super().record(event)
        self.exporter.export(event)
