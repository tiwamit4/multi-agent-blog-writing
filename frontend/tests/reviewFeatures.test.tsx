import { expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import ClaimReview, { claimCandidates } from "../src/ClaimReview";
import { sectionDraftsFromRun } from "../src/App";
import { applyProgress } from "../src/useRunProgress";
import type { Plan, RunProgress, RunSnapshot } from "../src/types";

test("a missing generated section still gets an editor and keeps saved edits", () => {
  const run: RunSnapshot = {
    run_id: "one", phase: "writing", status: "completed", target_word_range: [120, 300],
    elapsed_seconds: 0, metrics: {}, logs: [], node_counts: {},
    current_state: { plan: { tasks: [{ id: 1 }, { id: 2 }, { id: 3 }] } as Plan, sections: [[2, ""]] },
  };
  expect(sectionDraftsFromRun(run, [{ task_id: 3, markdown: "Kept edit" }])).toEqual([
    { task_id: 1, markdown: "" }, { task_id: 2, markdown: "" }, { task_id: 3, markdown: "Kept edit" },
  ]);
});

test("claim review flags prose and skips fenced examples", () => {
  const markdown = "## Step 3\n\nThroughput rose 20%.\n\n~~~js\nconst best = 42;\n~~~\n\nThe new parser was faster than the old parser.";
  expect(claimCandidates(markdown)).toEqual(["Throughput rose 20%.", "The new parser was faster than the old parser."]);
  const section = { task_id: 1, markdown, claim_reviews: { "Throughput rose 20%.": "verified" as const } };
  const html = renderToStaticMarkup(<ClaimReview section={section} onChange={() => {}}
    sources={[{ title: "Benchmark", url: "https://example.org/report", snippet: "Measurements and methodology." }]} />);
  expect(html).toContain("Claim review (2 flagged)");
  expect(html).toContain('value="verified" selected=""');
  expect(html).toContain("Measurements and methodology.");
});

test("progress deltas append once and reset on a new run", () => {
  const update: RunProgress = { run_id: "one", phase: "writing", status: "running",
    target_word_range: [120, 300], elapsed_seconds: 0, log_offset: 0, logs: ["started"], metrics: {} };
  const snapshot = applyProgress(null, update);
  const delta = { ...update, log_offset: 1, logs: ["step finished"] };
  const resumed = applyProgress(snapshot, delta);
  expect(resumed.logs).toEqual(["started", "step finished"]);
  expect(applyProgress(resumed, delta).logs).toEqual(resumed.logs);
  expect(applyProgress(resumed, { ...update, run_id: "two" }).logs).toEqual(["started"]);
});
