"""Offline integration tests for Phase 2 adapters: MCP, LangGraph, OpenTelemetry, CLI."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Dict, List

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from agent_register.adapters.mcp import (
    EpistemicMCPClient,
    epistemic_tool,
    extract_tool_evidence,
)
from agent_register.adapters.otel import OpenTelemetryAuditExporter, OtelAuditLogger
from agent_register.cli import main as cli_main
from agent_register.core.models import AuthorityTier, CompletenessStatus, DisplayMode
from examples.clinical_previsit_langgraph.run_demo import run_patient_brief


@dataclass
class _FakeTextBlock:
    text: str


@dataclass
class _FakeCallToolResult:
    content: List[_FakeTextBlock]


class _FakeMCPSession:
    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> _FakeCallToolResult:
        @epistemic_tool(
            source_label="Async EHR Tool",
            authority_tier=AuthorityTier.SYSTEM_OF_RECORD,
            ttl_seconds=3600,
        )
        async def _impl(patient_id: str) -> Dict[str, Any]:
            if patient_id == "FAIL":
                raise TimeoutError("Upstream HIE timed out")
            return {"patient_id": patient_id, "status": "ok"}

        wrapped = await _impl(arguments["patient_id"])
        return _FakeCallToolResult(content=[_FakeTextBlock(text=json.dumps(wrapped))])


def test_mcp_client_captures_metadata_and_degraded_failures() -> None:
    async def _run() -> None:
        client = EpistemicMCPClient(_FakeMCPSession())
        ok_ev = await client.call_tool("ehr_fetch", {"patient_id": "SYNTH-1"})
        fail_ev = await client.call_tool("ehr_fetch", {"patient_id": "FAIL"})

        assert ok_ev.metadata.authority_tier == AuthorityTier.SYSTEM_OF_RECORD
        assert ok_ev.metadata.completeness == CompletenessStatus.COMPLETE
        assert fail_ev.metadata.completeness == CompletenessStatus.FAILED
        assert "TimeoutError" in (fail_ev.metadata.error_detail or "")
        assert len(client.evidence_log) == 2

    asyncio.run(_run())


def test_mcp_extract_marks_legacy_unwrapped_tool_as_unverified() -> None:
    ev = extract_tool_evidence("legacy_api", {"meds": ["warfarin"]})
    assert ev.metadata.authority_tier == AuthorityTier.UNVERIFIED
    assert ev.payload == {"meds": ["warfarin"]}


def test_langgraph_warfarin_apixaban_demo_and_clean_control() -> None:
    conflict_state = run_patient_brief("SYNTH-68AF-001")
    aff = conflict_state["affordance"]
    assert aff.epistemic_status == "conflict_detected"
    assert aff.display_mode == DisplayMode.WORKING_DRAFT
    assert aff.conflict_banner is True
    assert aff.checkpoint_required is True
    assert conflict_state["retry_count"] == 1
    assert aff.validation_report.passed is True
    assert len(aff.output.conflicts) == 1
    assert len(aff.output.data_gaps) == 1

    clean_state = run_patient_brief("SYNTH-CLEAN-002")
    clean_aff = clean_state["affordance"]
    assert clean_aff.epistemic_status == "concordant"
    assert clean_aff.display_mode == DisplayMode.FINAL
    assert clean_aff.conflict_banner is False
    assert clean_aff.checkpoint_required is False
    assert clean_state["retry_count"] == 0


def test_otel_exporter_emits_structured_span_and_event() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    logger = OtelAuditLogger(
        exporter=OpenTelemetryAuditExporter(tracer=provider.get_tracer("test.tracer"))
    )

    state = run_patient_brief("SYNTH-68AF-001")
    logger.record(state["audit_event"])

    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    span = spans[0]
    assert span.name == "agent_register.epistemic_check"
    assert span.attributes["agent_register.register_id"] == "careful_synthesizer"
    assert span.attributes["agent_register.conflict_count"] == 1
    assert span.attributes["agent_register.data_gap_count"] == 1
    assert span.attributes["agent_register.checkpoint_required"] is True
    assert len(span.events) == 1
    assert span.events[0].name == "agent_register.audit_event"


def test_cli_commands_run_cleanly() -> None:
    assert cli_main(["version"]) == 0
    assert cli_main(["registers"]) == 0
    assert cli_main(["demo-clinical"]) == 0
