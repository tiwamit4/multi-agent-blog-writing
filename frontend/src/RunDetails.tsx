import ExecutionLogs from "./ExecutionLogs";
import type { RunSnapshot } from "./types";

export default function RunDetails({ run, active }: { run: RunSnapshot; active: boolean }) {
  const metrics = [
    ["Phase", run.phase.replaceAll("_", " ")],
    ["Status", run.status.replaceAll("_", " ")],
    ["Input tokens", Number(run.metrics.input_tokens ?? 0).toLocaleString()],
    ["Output tokens", Number(run.metrics.output_tokens ?? 0).toLocaleString()],
    ["LLM calls", String(run.metrics.llm_calls ?? 0)],
    ["Elapsed", `${run.elapsed_seconds.toFixed(1)}s`],
  ];
  return <details className="run-details" open={active || undefined}>
    <summary>Run details</summary>
    <dl className="metrics-grid">
      {metrics.map(([label, value]) => <div key={label}><dt className="label">{label}</dt><dd>{value}</dd></div>)}
    </dl>
    {run.logs.length > 0 && <ExecutionLogs logs={run.logs} />}
  </details>;
}
