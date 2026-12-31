import React, { useState } from "react";
import type { ProvenanceRef } from "../types/generated";

interface ProvenanceChipProps {
  provenance: ProvenanceRef;
}

export const ProvenanceChip: React.FC<ProvenanceChipProps> = ({ provenance }) => {
  const [expanded, setExpanded] = useState(false);
  const dateLabel = provenance.timestamp.slice(0, 10);

  return (
    <span style={{ display: "inline-block", marginRight: 6, marginTop: 4 }}>
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        style={{
          fontSize: 12,
          padding: "2px 8px",
          borderRadius: 999,
          border: "1px solid #cbd5e1",
          background: "#f1f5f9",
          color: "#1e293b",
          cursor: "pointer",
        }}
        title={`Source ID: ${provenance.source_id}`}
      >
        {provenance.source_label} · {dateLabel}
      </button>
      {expanded && provenance.excerpt && (
        <span
          style={{
            display: "block",
            fontSize: 12,
            marginTop: 4,
            padding: "4px 8px",
            background: "#ffffff",
            borderLeft: "2px solid #64748b",
            color: "#334155",
          }}
        >
          {provenance.excerpt} (<code>{provenance.source_id}</code>)
        </span>
      )}
    </span>
  );
};
