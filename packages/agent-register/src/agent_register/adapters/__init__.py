"""Thin runtime and observability adapters wrapping agent_register.core."""

from __future__ import annotations

from agent_register.adapters.crewai import CrewAISupervisorGuardrail
from agent_register.adapters.google_adk import GoogleADKEpistemicCallbacks
from agent_register.adapters.langgraph import (
    EpistemicGraphState,
    EpistemicPipelineRunner,
    epistemic_routing_edge,
    make_context_router_node,
    make_epistemic_validation_node,
)
from agent_register.adapters.mcp import (
    EPISTEMIC_META_KEY,
    EpistemicMCPClient,
    epistemic_tool,
    extract_tool_evidence,
    wrap_tool_payload,
)
from agent_register.adapters.openai_agents import OpenAIAgentsGuardrail, OpenAIGuardrailOutcome
from agent_register.adapters.otel import OpenTelemetryAuditExporter, OtelAuditLogger
from agent_register.adapters.temporal import (
    CheckpointDecision,
    EpistemicActivityInput,
    EpistemicActivityOutput,
    EpistemicHITLGate,
    EpistemicVerificationActivity,
)

__all__ = [
    "CheckpointDecision",
    "CrewAISupervisorGuardrail",
    "EPISTEMIC_META_KEY",
    "EpistemicActivityInput",
    "EpistemicActivityOutput",
    "EpistemicGraphState",
    "EpistemicHITLGate",
    "EpistemicMCPClient",
    "EpistemicPipelineRunner",
    "EpistemicVerificationActivity",
    "GoogleADKEpistemicCallbacks",
    "OpenAIAgentsGuardrail",
    "OpenAIGuardrailOutcome",
    "OpenTelemetryAuditExporter",
    "OtelAuditLogger",
    "epistemic_routing_edge",
    "epistemic_tool",
    "extract_tool_evidence",
    "make_context_router_node",
    "make_epistemic_validation_node",
    "wrap_tool_payload",
]
