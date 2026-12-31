import React, { useState } from "react";
import type { CheckpointItem, ReviewTelemetry } from "../types/generated";

interface SignOffCheckpointProps {
  checkpoints: CheckpointItem[];
  onConfirm: (telemetry: ReviewTelemetry) => void;
  buildTelemetry: (confirmedIds: string[]) => ReviewTelemetry;
}

export const SignOffCheckpoint: React.FC<SignOffCheckpointProps> = ({
  checkpoints,
  onConfirm,
  buildTelemetry,
}) => {
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const [submitted, setSubmitted] = useState(false);

  if (checkpoints.length === 0) {
    return null;
  }

  const requiredIds = checkpoints.filter((c) => c.required).map((c) => c.checkpoint_id);
  const allRequiredChecked = requiredIds.every((id) => Boolean(checked[id]));

  const toggle = (id: string) => {
    setChecked((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleSubmit = () => {
    if (!allRequiredChecked) return;
    const confirmedIds = Object.entries(checked)
      .filter(([, isChecked]) => isChecked)
      .map(([id]) => id);
    const telemetry = buildTelemetry(confirmedIds);
    setSubmitted(true);
    onConfirm(telemetry);
  };

  return (
    <div
      style={{
        marginTop: 16,
        padding: 14,
        border: "1px solid #f59e0b",
        background: "#fffbeb",
        borderRadius: 6,
      }}
    >
      <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 8, color: "#92400e" }}>
        Required Active Sign-Off Checkpoint
      </div>
      {checkpoints.map((chk) => (
        <label
          key={chk.checkpoint_id}
          style={{ display: "flex", alignItems: "flex-start", gap: 8, marginBottom: 8, fontSize: 14 }}
        >
          <input
            type="checkbox"
            checked={Boolean(checked[chk.checkpoint_id])}
            onChange={() => toggle(chk.checkpoint_id)}
            disabled={submitted}
          />
          <span>{chk.label}</span>
        </label>
      ))}
      <button
        type="button"
        onClick={handleSubmit}
        disabled={!allRequiredChecked || submitted}
        style={{
          marginTop: 4,
          padding: "8px 14px",
          borderRadius: 6,
          border: "none",
          background: allRequiredChecked && !submitted ? "#0f172a" : "#94a3b8",
          color: "#ffffff",
          fontWeight: 600,
          cursor: allRequiredChecked && !submitted ? "pointer" : "not-allowed",
        }}
      >
        {submitted ? "Checkpoint Confirmed" : "Confirm Active Verification"}
      </button>
    </div>
  );
};
