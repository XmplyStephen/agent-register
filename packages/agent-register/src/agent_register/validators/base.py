"""Base protocol for deterministic generic and domain-specific epistemic validators."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Sequence

from agent_register.core.models import (
    DataGap,
    DetectedConflict,
    EpistemicOutput,
    RoutingDecision,
    ToolEvidence,
    ValidationIssue,
)


@dataclass
class ValidatorResult:
    """Findings returned by a single deterministic validator."""

    issues: List[ValidationIssue] = field(default_factory=list)
    injected_conflicts: List[DetectedConflict] = field(default_factory=list)
    injected_data_gaps: List[DataGap] = field(default_factory=list)


class BaseValidator(ABC):
    """Abstract base class for deterministic epistemic validators."""

    name: str = "validator:base"

    def pre_scan_conflicts(
        self,
        evidence: Sequence[ToolEvidence],
        now: datetime,
    ) -> List[DetectedConflict]:
        """Optional pre-inference conflict scan over structured ToolEvidence."""
        return []

    @abstractmethod
    def validate(
        self,
        decision: RoutingDecision,
        output: EpistemicOutput,
        evidence: Sequence[ToolEvidence],
        now: datetime,
    ) -> ValidatorResult:
        """Validate candidate EpistemicOutput against captured ToolEvidence."""
