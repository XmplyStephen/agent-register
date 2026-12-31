import React, { useState } from "react";
import { useReviewTelemetry } from "../hooks/useReviewTelemetry";
import type { ReviewTelemetry, UIAffordancePayload } from "../types/generated";
import { ConflictBanner } from "./ConflictBanner";
import { ProvenanceChip } from "./ProvenanceChip";
import { SignOffCheckpoint } from "./SignOffCheckpoint";

interface WorkingDraftViewProps {
  payload: UIAffordancePayload;
  onReviewComplete?: (telemetry: ReviewTelemetry, editedDraft: string) => void;
  rubberStampThresholdMs?: number;
  nowFn?: () => number;
}

export const WorkingDraftView: React.FC<WorkingDraftViewProps> = ({
  payload,
  onReviewComplete,
  rubberStampThresholdMs = 2000,
  nowFn,
}) => {
  const [draftText, setDraftText] = useState(payload.output.summary);
  const [assumptionEdits, setAssumptionEdits] = useState<Record<string, string>>(() =>
    Object.fromEntries(payload.output.assumptions.map((a) => [a.assumption_id, a.statement]))
  );
  const { recordAssumptionEdit, recordOverride, buildTelemetry } = useReviewTelemetry({
    rubberStampThresholdMs,
    nowFn,
  });

  const isWorkingDraft = payload.display_mode === "working_draft";

  return (
    <article
      style={{
        background: "#ffffff",
        border: isWorkingDraft ? "2px dashed #64748b" : "1px solid #e2e8f0",
        borderRadius: 10,
        padding: 20,
      }}
    >
      <header style={{ display: "flex", justifyContent: "space-between", marginBottom: 12 }}>
        <span style={{ fontSize: 12, fontWeight: 700, textTransform: "uppercase", color: "#475569" }}>
          {isWorkingDraft ? "Editable Working Draft" : "Concordant Final Summary"} ·{" "}
          {payload.register_id}
        </span>
        <span
          style={{
            fontSize: 12,
            padding: "2px 8px",
            borderRadius: 999,
            background: payload.epistemic_status === "concordant" ? "#dcfce7" : "#fef3c7",
            color: payload.epistemic_status === "concordant" ? "#166534" : "#92400e",
          }}
        >
          {payload.epistemic_status}
        </span>
      </header>

      {payload.conflict_banner && (
        <ConflictBanner
          conflicts={payload.output.conflicts}
          dataGaps={payload.output.data_gaps}
          severity={payload.conflict_severity}
        />
      )}

      {isWorkingDraft ? (
        <label style={{ display: "block", marginBottom: 14 }}>
          <span style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
            Clinical Synthesis Draft (Editable)
          </span>
          <textarea
            aria-label="Editable synthesis draft"
            value={draftText}
            onChange={(e) => {
              setDraftText(e.target.value);
              recordOverride();
            }}
            rows={3}
            style={{
              width: "100%",
              padding: 10,
              borderRadius: 6,
              border: "1px solid #cbd5e1",
              fontFamily: "inherit",
              fontSize: 14,
              boxSizing: "border-box",
            }}
          />
        </label>
      ) : (
        <p style={{ fontSize: 15, lineHeight: 1.5, marginTop: 0 }}>{draftText}</p>
      )}

      {payload.output.verified_claims.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: "#475569", marginBottom: 6 }}>
            Source-Anchored Claims
          </div>
          {payload.output.verified_claims.map((claim) => (
            <div key={claim.claim_id} style={{ marginBottom: 8, fontSize: 14 }}>
              <div>{claim.statement}</div>
              <div>
                {claim.provenance.map((ref) => (
                  <ProvenanceChip key={`${claim.claim_id}_${ref.source_id}`} provenance={ref} />
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {payload.highlight_assumptions && payload.output.assumptions.length > 0 && (
        <div
          style={{
            marginTop: 14,
            padding: 12,
            background: "#eff6ff",
            borderLeft: "3px solid #2563eb",
            borderRadius: 6,
          }}
        >
          <div style={{ fontSize: 12, fontWeight: 700, color: "#1e40af", marginBottom: 6 }}>
            Visible Model Assumptions (Inspect or Edit)
          </div>
          {payload.output.assumptions.map((assumption) => (
            <input
              key={assumption.assumption_id}
              aria-label={`Assumption ${assumption.assumption_id}`}
              value={assumptionEdits[assumption.assumption_id] ?? assumption.statement}
              onChange={(e) => {
                setAssumptionEdits((prev) => ({
                  ...prev,
                  [assumption.assumption_id]: e.target.value,
                }));
                recordAssumptionEdit();
              }}
              style={{
                width: "100%",
                padding: "6px 8px",
                marginBottom: 6,
                borderRadius: 4,
                border: "1px solid #93c5fd",
                fontSize: 13,
                boxSizing: "border-box",
              }}
            />
          ))}
        </div>
      )}

      {payload.checkpoint_required && (
        <SignOffCheckpoint
          checkpoints={payload.checkpoints}
          buildTelemetry={buildTelemetry}
          onConfirm={(telemetry) => onReviewComplete?.(telemetry, draftText)}
        />
      )}
    </article>
  );
};
