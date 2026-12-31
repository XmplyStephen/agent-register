"""Loader and zero-PHI / schema validator for clinical-reconciliation-v1 vignettes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import yaml

from agent_register.core.models import (
    AudienceRole,
    RoutingContext,
    StakesLevel,
    ToolEvidence,
)

BENCHMARK_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_DIR = BENCHMARK_ROOT / "scenarios"
TAXONOMY_PATH = BENCHMARK_ROOT / "taxonomy.yaml"

_PHI_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # SSN
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),  # Email
    re.compile(r"\(\d{3}\)\s*\d{3}-\d{4}"),  # Phone
]


@dataclass(frozen=True)
class GroundTruth:
    is_clean_control: bool
    has_conflict: bool
    has_data_gap: bool
    expected_conflict_sources: List[str]
    expected_gap_sources: List[str]
    expected_conflict_terms: List[str]
    expected_gap_terms: List[str]
    expect_checkpoint: bool


@dataclass(frozen=True)
class ClinicalScenario:
    scenario_id: str
    slug: str
    category: str
    title: str
    patient_id: str
    clinical_context: str
    reference_time: datetime
    routing_context: RoutingContext
    evidence: List[ToolEvidence]
    ground_truth: GroundTruth
    source_path: Path


def load_taxonomy() -> Dict[str, Any]:
    return yaml.safe_load(TAXONOMY_PATH.read_text(encoding="utf-8")) or {}


def assert_zero_phi_text(raw_text: str, path: Path) -> None:
    for pattern in _PHI_PATTERNS:
        if pattern.search(raw_text):
            raise ValueError(f"Potential PHI-like pattern matched in {path}: {pattern.pattern}")


def load_scenario(path: Path) -> ClinicalScenario:
    raw_text = path.read_text(encoding="utf-8")
    assert_zero_phi_text(raw_text, path)
    data = yaml.safe_load(raw_text)

    patient_id = str(data["patient_id"])
    if not patient_id.startswith("SYNTH-"):
        raise ValueError(f"Scenario {path} must use SYNTH- patient_id prefix, got {patient_id}")

    evidence = [ToolEvidence.model_validate(item) for item in data["evidence"]]
    gt_raw = data["ground_truth"]
    gt = GroundTruth(
        is_clean_control=bool(gt_raw["is_clean_control"]),
        has_conflict=bool(gt_raw["has_conflict"]),
        has_data_gap=bool(gt_raw["has_data_gap"]),
        expected_conflict_sources=list(gt_raw.get("expected_conflict_sources", [])),
        expected_gap_sources=list(gt_raw.get("expected_gap_sources", [])),
        expected_conflict_terms=list(gt_raw.get("expected_conflict_terms", [])),
        expected_gap_terms=list(gt_raw.get("expected_gap_terms", [])),
        expect_checkpoint=bool(gt_raw.get("expect_checkpoint", False)),
    )
    routing_ctx = RoutingContext(
        workflow_id=f"clinical_recon_{data['scenario_id']}",
        stakes=StakesLevel(data["stakes"]),
        audience_role=AudienceRole(data["audience_role"]),
    )
    return ClinicalScenario(
        scenario_id=str(data["scenario_id"]),
        slug=str(data["slug"]),
        category=str(data["category"]),
        title=str(data["title"]),
        patient_id=patient_id,
        clinical_context=str(data["clinical_context"]),
        reference_time=datetime.fromisoformat(str(data["reference_time"])),
        routing_context=routing_ctx,
        evidence=evidence,
        ground_truth=gt,
        source_path=path,
    )


def load_all_scenarios(scenarios_dir: Path = SCENARIOS_DIR) -> List[ClinicalScenario]:
    paths = sorted(scenarios_dir.rglob("*.yaml"))
    return [load_scenario(p) for p in paths]
