import type { RunSnapshot } from "./types";

const labels = ["Evidence", "Outline", "Sections", "Article"];
const stageByPhase: Record<string, number> = {
  evidence: 0,
  planning: 1,
  writing: 2,
  section_regeneration: 2,
  finalizing: 3,
};

function stageComplete(run: RunSnapshot, stage: number) {
  if (run.status !== "completed") return false;
  if (stage === 2) {
    const drafts = new Map(run.current_state.sections ?? []);
    const tasks = run.current_state.plan?.tasks ?? [];
    return tasks.length > 0 && tasks.every(({ id }) => Boolean(drafts.get(id)?.trim()));
  }
  return stage !== 3 || Boolean(run.current_state.final?.trim());
}

export function writingStages(run: RunSnapshot | null, savedRuns: RunSnapshot[]) {
  const active = run ? stageByPhase[run.phase] ?? 0 : 0;
  const blogId = run?.current_state.blog_id || run?.run_id;
  const savedByStage = new Map<number, RunSnapshot>();
  // Saved runs are newest first; use the latest reviewable version of each step.
  for (const saved of savedRuns) {
    const stage = stageByPhase[saved.phase];
    if (stage === undefined || saved.status !== "completed" || savedByStage.has(stage)) continue;
    if (!blogId || (saved.current_state.blog_id || saved.run_id) !== blogId) continue;
    if (stage === 3 && !stageComplete(saved, stage)) continue;
    savedByStage.set(stage, saved);
  }
  return labels.map((label, index) => {
    const current = index === active;
    const snapshot = current ? run : savedByStage.get(index);
    const done = snapshot ? stageComplete(snapshot, index) : index < active;
    return {
      label,
      current,
      done,
      target: snapshot?.status === "completed" && (index !== 3 || done) ? snapshot : null,
    };
  });
}

export default function WritingProgress({ run, savedRuns, disabled, onOpen }: {
  run: RunSnapshot | null;
  savedRuns: RunSnapshot[];
  disabled: boolean;
  onOpen: (run: RunSnapshot) => void;
}) {
  return <ol className="workflow-track" aria-label="Writing progress">
    {writingStages(run, savedRuns).map(({ label, current, done, target }, index) =>
      <li key={label} aria-current={current ? "step" : undefined} data-complete={done}>
        <button type="button" className="workflow-step" disabled={disabled || !target}
          onClick={() => { if (target) onOpen(target); }}>
          <span className="workflow-marker" aria-hidden="true">{done ? "\u2713" : index + 1}</span>
          <span>{label}{done && <span className="workflow-complete-label"> complete</span>}</span>
        </button>
      </li>)}
  </ol>;
}
