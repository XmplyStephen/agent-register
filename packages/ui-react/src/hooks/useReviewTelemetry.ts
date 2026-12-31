import { useCallback, useRef, useState } from "react";
import type { ReviewTelemetry } from "../types/generated";

export interface UseReviewTelemetryOptions {
  rubberStampThresholdMs?: number;
  nowFn?: () => number;
}

export function useReviewTelemetry(options: UseReviewTelemetryOptions = {}) {
  const { rubberStampThresholdMs = 2000, nowFn = () => Date.now() } = options;
  const startedAtRef = useRef<number>(nowFn());
  const [assumptionsEdited, setAssumptionsEdited] = useState(0);
  const [overrideApplied, setOverrideApplied] = useState(false);

  const recordAssumptionEdit = useCallback(() => {
    setAssumptionsEdited((count) => count + 1);
  }, []);

  const recordOverride = useCallback(() => {
    setOverrideApplied(true);
  }, []);

  const resetTimer = useCallback(() => {
    startedAtRef.current = nowFn();
    setAssumptionsEdited(0);
    setOverrideApplied(false);
  }, [nowFn]);

  const buildTelemetry = useCallback(
    (confirmedCheckpointIds: string[]): ReviewTelemetry => {
      const durationMs = Math.max(0, Math.round(nowFn() - startedAtRef.current));
      return {
        review_duration_ms: durationMs,
        assumptions_edited: assumptionsEdited,
        checkpoints_confirmed: confirmedCheckpointIds,
        override_applied: overrideApplied,
        suspected_rubber_stamp: durationMs < rubberStampThresholdMs,
      };
    },
    [assumptionsEdited, nowFn, overrideApplied, rubberStampThresholdMs]
  );

  return {
    assumptionsEdited,
    overrideApplied,
    recordAssumptionEdit,
    recordOverride,
    resetTimer,
    buildTelemetry,
  };
}
