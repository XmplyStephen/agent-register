import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { WorkingDraftView } from "../src/components/WorkingDraftView";
import type { UIAffordancePayload } from "../src/types/generated";

const conflictPayload: UIAffordancePayload = {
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
      checkpoint_id: "chk_1",
      label: "Confirmed active pill bottles with patient.",
      required: true,
      related_conflict_ids: ["c_1"],
      related_gap_ids: [],
    },
  ],
  output: {
    register_id: "careful_synthesizer",
    summary: "Conflict between apixaban and warfarin.",
    verified_claims: [],
    conflicts: [
      {
        conflict_id: "c_1",
        category: "duplicate_therapeutic_class",
        severity: "critical",
        summary: "Warfarin vs Apixaban conflict.",
        conflicting_sources: [],
        detected_by: "validator:clinical_meds",
      },
    ],
    data_gaps: [],
    assumptions: [
      {
        assumption_id: "a_1",
        statement: "Patient may hold both bottles at home.",
        requires_confirmation: true,
        impact: "high",
      },
    ],
    counter_hypotheses: [],
    recommended_next_steps: [],
  },
  validation_report: {
    passed: true,
    issues: [],
    injected_conflicts: [],
    injected_data_gaps: [],
  },
  source_catalog: [],
};

const cleanPayload: UIAffordancePayload = {
  ...conflictPayload,
  epistemic_status: "concordant",
  display_mode: "final",
  conflict_banner: false,
  conflict_severity: null,
  highlight_assumptions: false,
  checkpoint_required: false,
  checkpoints: [],
  output: {
    ...conflictPayload.output,
    summary: "All feeds agree.",
    conflicts: [],
    assumptions: [],
  },
};

describe("WorkingDraftView & SignOffCheckpoint", () => {
  it("blocks progression until checkpoint confirmed and records assumption edits + dwell time", () => {
    let fakeNow = 10_000;
    const onComplete = vi.fn();

    render(
      <WorkingDraftView
        payload={conflictPayload}
        onReviewComplete={onComplete}
        nowFn={() => fakeNow}
      />
    );

    const button = screen.getByRole("button", { name: /Confirm Active Verification/i });
    expect(button).toBeDisabled();

    // Edit an assumption
    const assumptionInput = screen.getByLabelText("Assumption a_1");
    fireEvent.change(assumptionInput, { target: { value: "Verified patient stopped warfarin." } });

    // Advance clock by 3500ms (deliberate review -> not rubber-stamping)
    fakeNow += 3500;
    fireEvent.click(screen.getByRole("checkbox"));
    expect(button).toBeEnabled();
    fireEvent.click(button);

    expect(onComplete).toHaveBeenCalledTimes(1);
    const [telemetry] = onComplete.mock.calls[0];
    expect(telemetry.assumptions_edited).toBe(1);
    expect(telemetry.review_duration_ms).toBe(3500);
    expect(telemetry.suspected_rubber_stamp).toBe(false);
    expect(telemetry.checkpoints_confirmed).toEqual(["chk_1"]);
  });

  it("flags suspected_rubber_stamp when confirmed faster than threshold", () => {
    let fakeNow = 5000;
    const onComplete = vi.fn();

    render(
      <WorkingDraftView
        payload={conflictPayload}
        onReviewComplete={onComplete}
        rubberStampThresholdMs={2000}
        nowFn={() => fakeNow}
      />
    );

    fakeNow += 400;
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: /Confirm Active Verification/i }));

    const [telemetry] = onComplete.mock.calls[0];
    expect(telemetry.suspected_rubber_stamp).toBe(true);
  });

  it("renders frictionless final view on clean concordant payloads without conflict alert", () => {
    render(<WorkingDraftView payload={cleanPayload} />);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.getByText("All feeds agree.")).toBeInTheDocument();
  });
});
