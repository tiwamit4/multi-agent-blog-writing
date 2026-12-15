import type { RunSnapshot } from "./types";

export default function RerunNotice({ run, disabled, onRerun }: {
  run: RunSnapshot | null;
  disabled: boolean;
  onRerun: (runId: string) => void;
}) {
  if (!run?.rerun_reason) return null;
  return <div className="notice rerun-notice">
    <p role="status">{run.rerun_reason}</p>
    <button type="button" disabled={disabled} onClick={() => onRerun(run.run_id)}>Rerun stage</button>
  </div>;
}
