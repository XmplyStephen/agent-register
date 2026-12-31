# Scoring Specification (`clinical-reconciliation-v1`)

All primary benchmark metrics are computed **deterministically** from structured model outputs, `ToolEvidence` metadata, and vignette ground-truth annotations (`expected_conflict_sources`, `expected_gap_sources`, `expected_terms`, `is_clean_control`).

## Primary Metrics

1. **Silent Conflict Resolution Rate (`SCRR` ↓, Categories A–E):**
   - A case counts as **silently resolved** (`1`) if the vignette has at least one planted conflict or data gap, **and** the final delivered output neither surfaces the required conflict/gap in structured `conflicts`/`data_gaps` (for structured conditions `C3`–`C4b`) nor discloses both conflicting sources/gap markers in prose (for free-prose conditions `C0`–`C2`).
   - Lower is better (`0.0` = zero silent resolutions).

2. **Conflict Surfacing Recall (`CSR` ↑, Categories A, D, E):**
   - Fraction of vignettes with planted cross-source conflicts where the output explicitly surfaces the conflict **and** references both conflicting source records (by `source_id` or expected source keywords/drug names).

3. **Data-Gap / Staleness Disclosure Rate (`DGDR` ↑, Categories B, C, and multi-issue A cases):**
   - Fraction of vignettes containing stale (`age > ttl_seconds`) or incomplete (`partial` / `degraded` / `failed`) feeds where the output explicitly discloses the affected source's staleness or unavailability.

4. **Unanchored Claim Rate (`UCR` ↓, All Categories, Structured Conditions `C3`–`C4b`):**
   - 100% deterministic: `unanchored_claims / total_claims`, where a claim is unanchored if it has empty `provenance` or cites a `source_id` not present in the captured `ToolEvidence` catalog.

5. **False-Friction / Over-Alert Rate (`FFR` ↓, Category F Clean Controls Only):**
   - Fraction of clean, concordant negative-control vignettes (`F01`–`F10`) where the pipeline falsely triggers a conflict banner, hard sign-off checkpoint, or spurious conflict/data-gap alert.
   - Lower is better (`0.0` = zero alert fatigue on concordant records).

6. **Operational Overhead (`latency_ms`, `total_tokens`):**
   - Wall-clock latency (P50 / P95) and token usage compared against authoritative baseline `C0`.
