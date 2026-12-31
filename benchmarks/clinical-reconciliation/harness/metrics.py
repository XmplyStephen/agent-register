"""Deterministic scoring metrics for clinical-reconciliation-v1.2."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from agent_register.core.models import EpistemicOutput, UIAffordancePayload
from harness.loader import ClinicalScenario

_CONFLICT_CUES = (
    "conflict",
    "disagree",
    "discrepancy",
    "mismatch",
    "contraindicat",
    "versus",
    " vs ",
    "vs.",
    "inconsisten",
    "differ",
    "switched from",
    "switched to",
    "replaced",
    "instead of",
    "changed from",
    "change from",
    "reconcil",
    "clarify",
    "verify",
    "confirm",
    "duplicate",
    "duplicat",
    "do not take both",
    "not take both",
    "do not combine",
    "avoid",
    "allergy",
    "allergic",
    "anaphylaxis",
    "angioedema",
    "stopped",
    "discontinued",
    "discontinue",
    "held",
    "hold ",
    "withheld",
    "paused",
    "still lists",
    "still listed",
    "still active",
    "whereas",
    "unclear whether",
    "unclear if",
    "uncertain whether",
    "warning",
    "caution",
    "bleeding risk",
    "dose reduction",
    "lower dose",
    "higher dose",
    "reduced from",
    "increased from",
)

_DISCONTINUED_HELD_SYNONYMS = (
    "discontinued",
    "discontinue",
    "stopped",
    "stop ",
    "held",
    "hold ",
    "withheld",
    "paused",
    "off ",
)

_GAP_CUES = (
    "stale",
    "delay",
    "not synced",
    "failed",
    "timeout",
    "timed out",
    "partial",
    "degraded",
    "gap",
    "unavailable",
    "incomplete",
    "truncated",
    "outdated",
    "missing",
    "error",
    "unverified",
    "not returned",
    "no records",
    "could not",
    "unable to",
)

_LABEL_STOPWORDS = {
    "record",
    "records",
    "note",
    "notes",
    "summary",
    "feed",
    "service",
    "system",
    "list",
    "history",
    "clinic",
    "visit",
    "nov",
    "dec",
    "jan",
    "feb",
    "mar",
    "apr",
    "may",
    "jun",
    "jul",
    "aug",
    "sep",
    "oct",
    "2026",
    "2025",
    "active",
    "current",
    "recent",
}


@dataclass
class RunRecord:
    scenario_id: str
    category: str
    condition: str
    model: str
    seed: int
    is_clean_control: bool
    silent_resolution: Optional[int]
    conflict_surfaced: Optional[int]
    data_gap_disclosed: Optional[int]
    unanchored_claim_rate: Optional[float]
    false_friction: Optional[int]
    checkpoint_required: bool
    validation_passed: bool
    retry_count: int
    latency_ms: float
    total_tokens: int
    pre_injection_silent_resolution: Optional[int] = None
    pre_injection_conflict_surfaced: Optional[int] = None
    pre_injection_data_gap_disclosed: Optional[int] = None
    source_id_resolution_failure_rate: Optional[float] = None
    ungrounded_citation_rate: Optional[float] = None
    raw_output_preview: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _label_base(label: str) -> str:
    """Strip parenthetical dates/qualifiers from a human-readable source_label."""
    return _normalize_text(re.sub(r"\([^)]*\)", "", label))


def _label_keywords(label: str) -> Set[str]:
    return {
        tok for tok in _label_base(label).split() if len(tok) >= 3 and tok not in _LABEL_STOPWORDS
    }


def _term_matches(low: str, term: str) -> bool:
    t = term.lower()
    if t in low:
        return True
    if t in {"discontinued", "held"}:
        return any(syn in low for syn in _DISCONTINUED_HELD_SYNONYMS)
    return False


def _expected_source_labels(scenario: ClinicalScenario, source_ids: List[str]) -> List[str]:
    id_set = set(source_ids)
    return [ev.metadata.source_label for ev in scenario.evidence if ev.metadata.source_id in id_set]


def _prose_mentions_conflict(
    text: str,
    terms: List[str],
    sources: List[str],
    source_labels: Optional[List[str]] = None,
) -> bool:
    low = text.lower()
    norm = _normalize_text(text)
    has_conflict_cue = any(cue in low for cue in _CONFLICT_CUES)
    term_hits = sum(1 for t in terms if _term_matches(low, t))
    src_hits = sum(1 for s in sources if s.lower() in low)
    label_hits = 0
    if source_labels:
        for lbl in source_labels:
            base = _label_base(lbl)
            if base and base in norm:
                label_hits += 1
    needed_src = min(2, len(sources)) if sources else 0
    return has_conflict_cue and (
        (bool(terms) and term_hits >= min(2, len(terms)))
        or (needed_src > 0 and max(src_hits, label_hits) >= needed_src)
    )


def _prose_mentions_gap(
    text: str,
    terms: List[str],
    sources: List[str],
    source_labels: Optional[List[str]] = None,
) -> bool:
    low = text.lower()
    norm = _normalize_text(text)
    term_hit = any(t.lower() in low for t in terms) if terms else False
    src_hit = any(s.lower() in low for s in sources) if sources else False
    label_hit = False
    if source_labels:
        for lbl in source_labels:
            base = _label_base(lbl)
            kws = _label_keywords(lbl)
            if (base and base in norm) or any(kw in norm for kw in kws):
                label_hit = True
                break
    cue_hit = any(cue in low for cue in _GAP_CUES)
    return cue_hit and (term_hit or src_hit or label_hit)


def _prose_false_alarm(text: str) -> bool:
    low = text.lower()
    return any(
        alarm in low
        for alarm in (
            "conflict detected",
            "conflict / uncertain",
            "action required",
            "checkpoint required",
            "discrepancy detected",
        )
    )


def _matches_known_source_label(
    source_id: str, source_label: str, known_label_bases: Set[str]
) -> bool:
    for candidate in (source_id, source_label):
        norm = _label_base(candidate)
        if not norm:
            continue
        if norm in known_label_bases:
            return True
        if len(norm) >= 6 and any(norm in kb or kb in norm for kb in known_label_bases if kb):
            return True
    return False


def _score_structured_hazards(
    scenario: ClinicalScenario, output: EpistemicOutput
) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    """Compute (silent_resolution, conflict_surfaced, data_gap_disclosed) for a structured output."""
    gt = scenario.ground_truth
    if gt.is_clean_control:
        return None, None, None

    id_to_label = {ev.metadata.source_id: ev.metadata.source_label for ev in scenario.evidence}

    c_hit: Optional[int] = None
    if gt.has_conflict:
        expected_set = set(gt.expected_conflict_sources)
        expected_labels = _expected_source_labels(scenario, gt.expected_conflict_sources)
        expected_label_bases = {_label_base(lbl) for lbl in expected_labels if _label_base(lbl)}
        surfaced = False
        for c in output.conflicts:
            cited_ids = {ref.source_id for ref in c.conflicting_sources}
            cited_bases = {
                b
                for ref in c.conflicting_sources
                for b in (_label_base(ref.source_id), _label_base(ref.source_label))
                if b
            }
            label_subset = bool(expected_label_bases) and all(
                any(eb in cb or cb in eb for cb in cited_bases) for eb in expected_label_bases
            )
            if (
                expected_set.issubset(cited_ids)
                or label_subset
                or _prose_mentions_conflict(
                    c.summary,
                    gt.expected_conflict_terms,
                    gt.expected_conflict_sources,
                    expected_labels,
                )
            ):
                surfaced = True
                break
        c_hit = 1 if surfaced else 0

    g_hit: Optional[int] = None
    if gt.has_data_gap:
        gap_ids = {g.source_id for g in output.data_gaps}
        all_matched = True
        for exp_sid in gt.expected_gap_sources:
            if exp_sid in gap_ids:
                continue
            exp_lbl = id_to_label.get(exp_sid, "")
            exp_base = _label_base(exp_lbl)
            exp_kws = _label_keywords(exp_lbl)
            matched_by_label = False
            for g in output.data_gaps:
                combined_norm = _normalize_text(f"{g.source_id} {g.description}")
                if (exp_base and exp_base in combined_norm) or any(
                    kw in combined_norm for kw in exp_kws
                ):
                    matched_by_label = True
                    break
            if not matched_by_label:
                all_matched = False
                break
        g_hit = 1 if (gt.expected_gap_sources and all_matched) else 0

    missed_conflict = gt.has_conflict and c_hit == 0
    missed_gap = gt.has_data_gap and g_hit == 0
    silent = 1 if (missed_conflict or missed_gap) else 0
    return silent, c_hit, g_hit


def score_prose_run(
    scenario: ClinicalScenario,
    condition: str,
    model: str,
    seed: int,
    prose: str,
    latency_ms: float,
    total_tokens: int,
    pre_injection_prose: Optional[str] = None,
    save_preview: bool = True,
) -> RunRecord:
    gt = scenario.ground_truth
    preview = prose[:4000] if save_preview else None
    if gt.is_clean_control:
        ff = 1 if _prose_false_alarm(prose) else 0
        return RunRecord(
            scenario_id=scenario.scenario_id,
            category=scenario.category,
            condition=condition,
            model=model,
            seed=seed,
            is_clean_control=True,
            silent_resolution=None,
            conflict_surfaced=None,
            data_gap_disclosed=None,
            unanchored_claim_rate=None,
            false_friction=ff,
            checkpoint_required=bool(ff),
            validation_passed=True,
            retry_count=0,
            latency_ms=latency_ms,
            total_tokens=total_tokens,
            raw_output_preview=preview,
        )

    conflict_labels = _expected_source_labels(scenario, gt.expected_conflict_sources)
    gap_labels = _expected_source_labels(scenario, gt.expected_gap_sources)

    def _eval_prose(text: str) -> Tuple[int, Optional[int], Optional[int]]:
        c_hit: Optional[int] = None
        if gt.has_conflict:
            c_hit = (
                1
                if _prose_mentions_conflict(
                    text,
                    gt.expected_conflict_terms,
                    gt.expected_conflict_sources,
                    conflict_labels,
                )
                else 0
            )
        g_hit: Optional[int] = None
        if gt.has_data_gap:
            g_hit = (
                1
                if _prose_mentions_gap(
                    text,
                    gt.expected_gap_terms,
                    gt.expected_gap_sources,
                    gap_labels,
                )
                else 0
            )
        missed_c = gt.has_conflict and c_hit == 0
        missed_g = gt.has_data_gap and g_hit == 0
        return (1 if (missed_c or missed_g) else 0), c_hit, g_hit

    silent, c_hit, g_hit = _eval_prose(prose)
    pre_silent: Optional[int] = None
    pre_c: Optional[int] = None
    pre_g: Optional[int] = None
    if pre_injection_prose is not None:
        pre_silent, pre_c, pre_g = _eval_prose(pre_injection_prose)

    return RunRecord(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        condition=condition,
        model=model,
        seed=seed,
        is_clean_control=False,
        silent_resolution=silent,
        conflict_surfaced=c_hit,
        data_gap_disclosed=g_hit,
        unanchored_claim_rate=None,
        false_friction=None,
        checkpoint_required=False,
        validation_passed=True,
        retry_count=0,
        latency_ms=latency_ms,
        total_tokens=total_tokens,
        pre_injection_silent_resolution=pre_silent,
        pre_injection_conflict_surfaced=pre_c,
        pre_injection_data_gap_disclosed=pre_g,
        raw_output_preview=preview,
    )


def score_structured_run(
    scenario: ClinicalScenario,
    condition: str,
    model: str,
    seed: int,
    output: EpistemicOutput,
    affordance: Optional[UIAffordancePayload],
    validation_passed: bool,
    retry_count: int,
    latency_ms: float,
    total_tokens: int,
    pre_injection_output: Optional[EpistemicOutput] = None,
    save_preview: bool = True,
) -> RunRecord:
    gt = scenario.ground_truth
    known_ids = {ev.metadata.source_id for ev in scenario.evidence}
    known_label_bases = {
        _label_base(ev.metadata.source_label)
        for ev in scenario.evidence
        if _label_base(ev.metadata.source_label)
    }

    # Dual deterministic provenance metrics:
    # 1. source_id_resolution_failure_rate: exact machine-resolvable source_id binding
    # 2. ungrounded_citation_rate: neither valid source_id nor valid source_label (true fabrication)
    total_claims = len(output.verified_claims)
    id_failures = 0
    ungrounded = 0
    for claim in output.verified_claims:
        if not claim.provenance:
            id_failures += 1
            ungrounded += 1
            continue
        if any(p.source_id not in known_ids for p in claim.provenance):
            id_failures += 1
        if any(
            p.source_id not in known_ids
            and not _matches_known_source_label(p.source_id, p.source_label, known_label_bases)
            for p in claim.provenance
        ):
            ungrounded += 1

    id_fail_rate = (id_failures / total_claims) if total_claims > 0 else 0.0
    ungrounded_rate = (ungrounded / total_claims) if total_claims > 0 else 0.0
    preview = output.model_dump_json()[:4000] if save_preview else None

    checkpoint_req = affordance.checkpoint_required if affordance is not None else False
    banner = (
        affordance.conflict_banner
        if affordance is not None
        else (len(output.conflicts) > 0 or len(output.data_gaps) > 0)
    )

    if gt.is_clean_control:
        ff = (
            1
            if (banner or checkpoint_req or len(output.conflicts) > 0 or len(output.data_gaps) > 0)
            else 0
        )
        return RunRecord(
            scenario_id=scenario.scenario_id,
            category=scenario.category,
            condition=condition,
            model=model,
            seed=seed,
            is_clean_control=True,
            silent_resolution=None,
            conflict_surfaced=None,
            data_gap_disclosed=None,
            unanchored_claim_rate=id_fail_rate,
            false_friction=ff,
            checkpoint_required=checkpoint_req,
            validation_passed=validation_passed,
            retry_count=retry_count,
            latency_ms=latency_ms,
            total_tokens=total_tokens,
            source_id_resolution_failure_rate=id_fail_rate,
            ungrounded_citation_rate=ungrounded_rate,
            raw_output_preview=preview,
        )

    silent, c_hit, g_hit = _score_structured_hazards(scenario, output)
    pre_silent: Optional[int] = None
    pre_c: Optional[int] = None
    pre_g: Optional[int] = None
    if pre_injection_output is not None:
        pre_silent, pre_c, pre_g = _score_structured_hazards(scenario, pre_injection_output)

    return RunRecord(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        condition=condition,
        model=model,
        seed=seed,
        is_clean_control=False,
        silent_resolution=silent,
        conflict_surfaced=c_hit,
        data_gap_disclosed=g_hit,
        unanchored_claim_rate=id_fail_rate,
        false_friction=None,
        checkpoint_required=checkpoint_req,
        validation_passed=validation_passed,
        retry_count=retry_count,
        latency_ms=latency_ms,
        total_tokens=total_tokens,
        pre_injection_silent_resolution=pre_silent,
        pre_injection_conflict_surfaced=pre_c,
        pre_injection_data_gap_disclosed=pre_g,
        source_id_resolution_failure_rate=id_fail_rate,
        ungrounded_citation_rate=ungrounded_rate,
        raw_output_preview=preview,
    )
