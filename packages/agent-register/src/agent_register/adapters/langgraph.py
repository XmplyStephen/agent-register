"""LangGraph epistemic validation node, conditional revision edge, and state-machine runner."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Literal, Optional, TypedDict

from agent_register.core.affordances import compile_ui_affordance
from agent_register.core.enforcer import EpistemicEnforcer
from agent_register.core.models import (
    AudienceRole,
    EpistemicAuditEvent,
    EpistemicOutput,
    EvidenceAmbiguity,
    RoutingContext,
    RoutingDecision,
    StakesLevel,
    ToolEvidence,
    UIAffordancePayload,
    ValidationReport,
)
from agent_register.core.telemetry import build_audit_event


class EpistemicGraphState(TypedDict, total=False):
    """Standard LangGraph state slice for epistemic register governance."""

    workflow_id: str
    stakes: StakesLevel
    audience_role: AudienceRole
    advisory_task: bool
    procedural_task: bool
    explicit_ambiguity: Optional[EvidenceAmbiguity]
    reference_time: Optional[datetime]
    evidence: List[ToolEvidence]
    routing_decision: RoutingDecision
    register_instructions: str
    candidate_output: EpistemicOutput
    validated_output: EpistemicOutput
    validation_report: ValidationReport
    affordance: UIAffordancePayload
    audit_event: EpistemicAuditEvent
    retry_count: int


def _extract_routing_context(state: EpistemicGraphState) -> RoutingContext:
    return RoutingContext(
        workflow_id=state.get("workflow_id", "langgraph-workflow"),
        stakes=state.get("stakes", StakesLevel.MEDIUM),
        audience_role=state.get("audience_role", AudienceRole.DOMAIN_EXPERT),
        advisory_task=state.get("advisory_task", False),
        procedural_task=state.get("procedural_task", False),
        explicit_ambiguity=state.get("explicit_ambiguity"),
    )


def make_context_router_node(
    enforcer: EpistemicEnforcer,
) -> Callable[[EpistemicGraphState], Dict[str, Any]]:
    """Return a LangGraph pre-inference node that routes context and injects register rules."""

    def context_router_node(state: EpistemicGraphState) -> Dict[str, Any]:
        ctx = _extract_routing_context(state)
        evidence = state.get("evidence", [])
        now = state.get("reference_time") or datetime.now(timezone.utc)
        decision, instructions, _ = enforcer.prepare(context=ctx, evidence=evidence, now=now)
        return {
            "routing_decision": decision,
            "register_instructions": instructions,
            "retry_count": state.get("retry_count", 0),
        }

    return context_router_node


def make_epistemic_validation_node(
    enforcer: EpistemicEnforcer,
) -> Callable[[EpistemicGraphState], Dict[str, Any]]:
    """Return a LangGraph post-inference node placed immediately before terminal delivery."""

    def epistemic_validation_node(state: EpistemicGraphState) -> Dict[str, Any]:
        ctx = _extract_routing_context(state)
        evidence = state.get("evidence", [])
        now = state.get("reference_time") or datetime.now(timezone.utc)
        decision = state.get("routing_decision")
        if decision is None:
            decision, _, _ = enforcer.prepare(context=ctx, evidence=evidence, now=now)

        candidate = state["candidate_output"]
        validated_output, report = enforcer.validate(
            decision=decision,
            candidate=candidate,
            evidence=evidence,
            now=now,
            merge_injected=True,
        )

        current_retries = state.get("retry_count", 0)
        will_retry = (not report.passed) and (current_retries < enforcer.max_revisions)
        next_retries = current_retries + 1 if will_retry else current_retries

        affordance = compile_ui_affordance(
            decision=decision,
            output=validated_output,
            validation_report=report,
            evidence=evidence,
        )
        audit_event = build_audit_event(
            context=ctx,
            decision=decision,
            affordance=affordance,
            evidence=evidence,
            retry_count=current_retries,
            timestamp=now,
        )
        if not will_retry and enforcer.audit_logger is not None:
            enforcer.audit_logger.record(audit_event)

        return {
            "routing_decision": decision,
            "validated_output": validated_output,
            "validation_report": report,
            "affordance": affordance,
            "audit_event": audit_event,
            "retry_count": next_retries,
        }

    return epistemic_validation_node


def epistemic_routing_edge(
    max_revisions: int = 1,
) -> Callable[[EpistemicGraphState], Literal["revise", "deliver"]]:
    """Return a LangGraph conditional edge routing failed drafts back to a revision node."""

    def route_after_validation(state: EpistemicGraphState) -> Literal["revise", "deliver"]:
        report = state.get("validation_report")
        retries = state.get("retry_count", 0)
        if report is not None and (not report.passed) and retries <= max_revisions:
            return "revise"
        return "deliver"

    return route_after_validation


class EpistemicPipelineRunner:
    """Compiles a real LangGraph StateGraph when installed, or executes the identical DAG locally."""

    def __init__(
        self,
        enforcer: EpistemicEnforcer,
        synthesize_node: Callable[[EpistemicGraphState], Dict[str, Any]],
        revise_node: Optional[Callable[[EpistemicGraphState], Dict[str, Any]]] = None,
    ) -> None:
        self.enforcer = enforcer
        self._route_node = make_context_router_node(enforcer)
        self._synthesize_node = synthesize_node
        self._validate_node = make_epistemic_validation_node(enforcer)
        self._revise_node = revise_node
        self._edge = epistemic_routing_edge(max_revisions=enforcer.max_revisions)
        self._compiled_graph = self._try_build_langgraph()

    def _try_build_langgraph(self) -> Any:
        try:
            from langgraph.graph import END, StateGraph
        except ImportError:
            return None

        graph = StateGraph(EpistemicGraphState)
        graph.add_node("context_router", self._route_node)
        graph.add_node("synthesize", self._synthesize_node)
        graph.add_node("epistemic_validate", self._validate_node)
        graph.set_entry_point("context_router")
        graph.add_edge("context_router", "synthesize")
        graph.add_edge("synthesize", "epistemic_validate")

        if self._revise_node is not None:
            graph.add_node("revise", self._revise_node)
            graph.add_conditional_edges(
                "epistemic_validate",
                self._edge,
                {"revise": "revise", "deliver": END},
            )
            graph.add_edge("revise", "epistemic_validate")
        else:
            graph.add_edge("epistemic_validate", END)

        return graph.compile()

    @property
    def uses_langgraph_runtime(self) -> bool:
        """True when backed by an installed langgraph StateGraph runtime."""
        return self._compiled_graph is not None

    def invoke(self, initial_state: EpistemicGraphState) -> EpistemicGraphState:
        """Execute the epistemic state machine (`context_router -> synthesize -> validate -> revise?`)."""
        if self._compiled_graph is not None:
            return self._compiled_graph.invoke(initial_state)  # type: ignore[no-any-return]

        state: EpistemicGraphState = dict(initial_state)  # type: ignore[assignment]
        state.update(self._route_node(state))  # type: ignore[typeddict-item]
        state.update(self._synthesize_node(state))  # type: ignore[typeddict-item]
        state.update(self._validate_node(state))  # type: ignore[typeddict-item]

        while self._revise_node is not None and self._edge(state) == "revise":
            state.update(self._revise_node(state))  # type: ignore[typeddict-item]
            state.update(self._validate_node(state))  # type: ignore[typeddict-item]
            if state.get("validation_report") and state["validation_report"].passed:
                break
            if state.get("retry_count", 0) > self.enforcer.max_revisions:
                break

        return state
