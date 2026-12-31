import React from "react";
import type { ConflictSeverity, DataGap, DetectedConflict } from "../types/generated";
import { ProvenanceChip } from "./ProvenanceChip";

interface ConflictBannerProps {
  conflicts: DetectedConflict[];
  dataGaps: DataGap[];
  severity?: ConflictSeverity | null;
}

export const ConflictBanner: React.FC<ConflictBannerProps> = ({
  conflicts,
  dataGaps,
  severity,
}) => {
  if (conflicts.length === 0 && dataGaps.length === 0) {
    return null;
  }

  const isCritical = severity === "critical" || severity === "high";
  const borderColor = isCritical ? "#dc2626" : "#d97706";
  const bgColor = isCritical ? "#fef2f2" : "#fffbeb";
  const titleColor = isCritical ? "#991b1b" : "#92400e";

  return (
    <section
      role="alert"
      aria-label="Epistemic Conflict and Data Gap Alert"
      style={{
        borderLeft: `4px solid ${borderColor}`,
        background: bgColor,
        padding: "12px 16px",
        borderRadius: 6,
        marginBottom: 16,
      }}
    >
      <div style={{ fontWeight: 700, color: titleColor, marginBottom: 8 }}>
        {conflicts.length > 0
          ? "Conflict Detected (Action Required)"
          : "Evidence Gap Detected (Review Required)"}
      </div>

      {conflicts.map((conflict) => (
        <div key={conflict.conflict_id} style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 14, color: "#111827" }}>{conflict.summary}</div>
          <div>
            {conflict.conflicting_sources.map((ref) => (
              <ProvenanceChip key={`${conflict.conflict_id}_${ref.source_id}`} provenance={ref} />
            ))}
          </div>
        </div>
      ))}

      {dataGaps.map((gap) => (
        <div key={gap.gap_id} style={{ fontSize: 13, color: "#78350f", marginTop: 6 }}>
          <strong>Data Gap ({gap.reason}):</strong> {gap.description}
        </div>
      ))}
    </section>
  );
};
