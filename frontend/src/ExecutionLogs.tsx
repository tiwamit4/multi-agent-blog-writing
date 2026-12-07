import { useState } from "react";

export default function ExecutionLogs({ logs }: { logs: string[] }) {
  const [issuesOnly, setIssuesOnly] = useState(false);
  const rows = logs.map((line, index) => {
    const match = /^(\S+) (INFO|WARNING|ERROR) \[([^\]]+)\] (?:\[([^\]]+)\] )?([\s\S]*)$/.exec(line);
    return match ? { index, time: match[1], level: match[2], step: match[4] ?? match[3], message: match[5] }
      : { index, time: "", level: "", step: "Saved event", message: line };
  });
  const visible = issuesOnly ? rows.filter(r => ["WARNING", "ERROR"].includes(r.level)) : rows;
  return <details className="panel log-panel"><summary>Execution logs ({logs.length})</summary>
    <label className="log-filter"><input type="checkbox" checked={issuesOnly} onChange={e => setIssuesOnly(e.target.checked)} />
      Warnings and errors only</label>
    {visible.length ? <div className="execution-trace table-scroll"><table>
      <thead><tr><th>Time (local)</th><th>Level</th><th>Step</th><th>Event</th></tr></thead>
      <tbody>{visible.map(r => <tr key={r.index}><td><time title={r.time}>{r.time ? new Date(r.time).toLocaleTimeString() : ""}</time></td>
        <td>{({ INFO: "Info", WARNING: "Warning", ERROR: "Error" } as Record<string,string>)[r.level] ?? ""}</td>
        <td>{r.step}</td><td>{r.message}</td></tr>)}</tbody>
    </table></div> : <p>No warnings or errors in this phase.</p>}
  </details>;
}
