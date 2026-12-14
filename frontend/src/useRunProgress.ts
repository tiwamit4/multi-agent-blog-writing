import { useEffect, type Dispatch, type SetStateAction } from "react";
import { getRun, getRunProgress } from "./api";
import type { RunProgress, RunSnapshot } from "./types";

export const terminalStatuses = new Set(["completed", "cancelled", "failed", "interrupted"]);

export function applyProgress(previous: RunSnapshot | null, progress: RunProgress): RunSnapshot {
  const base = previous?.run_id === progress.run_id ? previous : null;
  const { log_offset, logs, ...summary } = progress;
  return {
    ...summary,
    current_state: base?.current_state ?? {},
    node_counts: base?.node_counts ?? {},
    logs: [...(base?.logs.slice(0, log_offset) ?? []), ...logs],
  };
}

export function useRunProgress(runId: string, finished: boolean,
  setRun: Dispatch<SetStateAction<RunSnapshot | null>>, setError: (message: string) => void) {
  useEffect(() => {
    if (!runId || finished) return;
    const controller = new AbortController();
    let after = 0;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const update = await getRunProgress(runId, after, controller.signal);
        if (controller.signal.aborted) return;
        if (terminalStatuses.has(update.status)) {
          const snapshot = await getRun(runId);
          if (!controller.signal.aborted) {
            setRun(snapshot);
            setError("");
          }
          return;
        }
        after = update.log_offset + update.logs.length;
        setRun(previous => applyProgress(previous, update));
        setError("");
      } catch (error) {
        if (!controller.signal.aborted) setError(error instanceof Error ? error.message : String(error));
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 1500);
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [runId, finished, setRun, setError]);
}
