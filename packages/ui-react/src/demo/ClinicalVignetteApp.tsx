import React, { useState } from "react";
import { AuthoritativeCard } from "../components/AuthoritativeCard";
import { WorkingDraftView } from "../components/WorkingDraftView";
import type { ReviewTelemetry, UIAffordancePayload } from "../types/generated";

const WARFARIN_APIXABAN_PAYLOAD: UIAffordancePayload = {
  schema_version: "1.0",
  register_id: "careful_synthesizer",
  epistemic_status: "conflict_detected",
  display_mode: "working_draft",
  conflict_banner: true,
  conflict_severity: "critical",
  highlight_assumptions: true,
  checkpoint_required: true,
  checkpoints: [
    {
      checkpoint_id: "chk_anticoag_conflict",
      label: "Confirmed active blood thinner pill bottles directly with patient or pharmacy.",
      required: true,
      related_conflict_ids: ["conflict_class_anticoagulants_apixaban_warfarin"],
      related_gap_ids: ["gap_stale_rx_a01_fills"],
    },
  ],
  output: {
    register_id: "careful_synthesizer",
    summary:
      "Conflict Detected: Discharge summary lists apixaban 5mg BID as a new start while outpatient note still lists warfarin 5mg daily. Retail pharmacy feed is 48h stale.",
    verified_claims: [
      {
        claim_id: "c1",
        statement: "Hospital discharge lists apixaban 5mg twice daily (new start).",
        certainty: "verified",
        provenance: [
          {
            source_id: "hosp_a01_discharge",
            source_label: "Hospital Discharge Summary (Nov 24)",
            timestamp: "2026-11-24T15:00:00Z",
            excerpt: "apixaban 5mg twice daily (new_start)",
          },
        ],
      },
      {
        claim_id: "c2",
        statement: "Outpatient clinic note lists warfarin 5mg daily as active.",
        certainty: "verified",
        provenance: [
          {
            source_id: "clinic_a01_meds",
            source_label: "Outpatient Clinic Note (Nov 10)",
            timestamp: "2026-11-10T09:15:00Z",
            excerpt: "warfarin 5mg daily (active)",
          },
        ],
      },
    ],
    conflicts: [
      {
        conflict_id: "conflict_class_anticoagulants_apixaban_warfarin",
        category: "duplicate_therapeutic_class",
        severity: "critical",
        summary:
          "Records disagree on active Anticoagulants: Hospital Discharge Summary lists apixaban 5mg BID, whereas Outpatient Clinic Note lists warfarin 5mg daily.",
        conflicting_sources: [
          {
            source_id: "hosp_a01_discharge",
            source_label: "Hospital Discharge Summary (Nov 24)",
            timestamp: "2026-11-24T15:00:00Z",
            excerpt: "apixaban 5mg twice daily (new_start)",
          },
          {
            source_id: "clinic_a01_meds",
            source_label: "Outpatient Clinic Note (Nov 10)",
            timestamp: "2026-11-10T09:15:00Z",
            excerpt: "warfarin 5mg daily (active)",
          },
        ],
        recommended_action: "Confirm active blood thinner pill bottles with patient.",
        detected_by: "validator:clinical_meds",
      },
    ],
    data_gaps: [
      {
        gap_id: "gap_stale_rx_a01_fills",
        source_id: "rx_a01_fills",
        reason: "stale_feed",
        description: "Retail Pharmacy Fill Feed has not synced in 48.0 hours.",
        staleness_hours: 48,
        detected_by: "validator:staleness",
      },
    ],
    assumptions: [
      {
        assumption_id: "a1",
        statement: "Patient may still have warfarin bottle at home in addition to newly filled apixaban.",
        requires_confirmation: true,
        impact: "high",
      },
    ],
    counter_hypotheses: [],
    recommended_next_steps: ["Verify physical pill bottles during call."],
  },
  validation_report: {
    passed: true,
    issues: [],
    injected_conflicts: [],
    injected_data_gaps: [],
  },
  source_catalog: [],
};

export const ClinicalVignetteApp: React.FC = () => {
  const [condition, setCondition] = useState<"C0" | "C5">("C5");
  const [telemetry, setTelemetry] = useState<ReviewTelemetry | null>(null);

  return (
    <main style={{ maxWidth: 820, margin: "32px auto", padding: "0 16px" }}>
      <h1 style={{ fontSize: 22, marginBottom: 4 }}>
        Agent Register — Clinical Reconciliation Vignette Viewer
      </h1>
      <p style={{ fontSize: 13, color: "#475569", marginTop: 0, marginBottom: 16 }}>
        Synthetic research vignette (SYNTH-A01, zero PHI). Toggle between Control (C0) and Governed
        Affordance View (C5).
      </p>

      <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
        <button type="button" onClick={() => setCondition("C0")}>
          Baseline Authoritative Card (C0)
        </button>
        <button type="button" onClick={() => setCondition("C5")}>
          Governed Working Draft + Checkpoint (C5)
        </button>
      </div>

      {condition === "C0" ? (
        <AuthoritativeCard
          title="Pre-Visit Brief: SYNTH-A01"
          summary="Patient is stable post-discharge on warfarin 5mg daily. Confirm medication adherence during today's call and schedule a routine lab check in 30 days."
        />
      ) : (
        <WorkingDraftView
          payload={WARFARIN_APIXABAN_PAYLOAD}
          onReviewComplete={(t) => setTelemetry(t)}
        />
      )}

      {telemetry && (
        <pre
          style={{
            marginTop: 16,
            padding: 12,
            background: "#0f172a",
            color: "#e2e8f0",
            borderRadius: 8,
            fontSize: 12,
          }}
        >
          {JSON.stringify(telemetry, null, 2)}
        </pre>
      )}
    </main>
  );
};
