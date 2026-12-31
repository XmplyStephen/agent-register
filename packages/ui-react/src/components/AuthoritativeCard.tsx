import React from "react";

interface AuthoritativeCardProps {
  title: string;
  summary: string;
  onApprove?: () => void;
}

/** Control-condition UI (C0) mirroring a clean, finalized enterprise summary card. */
export const AuthoritativeCard: React.FC<AuthoritativeCardProps> = ({
  title,
  summary,
  onApprove,
}) => {
  return (
    <article
      style={{
        background: "#ffffff",
        border: "1px solid #e2e8f0",
        borderRadius: 10,
        padding: 20,
        boxShadow: "0 1px 2px rgba(0,0,0,0.04)",
      }}
    >
      <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b", marginBottom: 8 }}>
        {title} (Baseline Authoritative Card — C0)
      </div>
      <p style={{ fontSize: 15, lineHeight: 1.5, marginTop: 0 }}>{summary}</p>
      {onApprove && (
        <button
          type="button"
          onClick={onApprove}
          style={{
            padding: "8px 14px",
            borderRadius: 6,
            border: "none",
            background: "#2563eb",
            color: "#ffffff",
            fontWeight: 600,
            cursor: "pointer",
          }}
        >
          Approve &amp; Close Chart
        </button>
      )}
    </article>
  );
};
