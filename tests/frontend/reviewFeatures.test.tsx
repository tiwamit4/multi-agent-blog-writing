import { expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import ClaimReview, { claimCandidates } from "../../frontend/src/ClaimReview";
import { sectionDraftsFromRun } from "../../frontend/src/App";
import SectionReview, { appendCitations, reviewStatus } from "../../frontend/src/SectionReview";
import { applyProgress } from "../../frontend/src/useRunProgress";
import type { Plan, RunProgress, RunSnapshot } from "../../frontend/src/types";

test("section readiness does not reuse a citation result after a draft changes", () => {
  const section = { task_id: 1, markdown: "There is a draft." };
  const check = { ...section, has_body: true, requires_citations: true, linked_source_indexes: [] };
  expect(reviewStatus(section, check)).toBe("missing-citation");
  expect(reviewStatus(section, { ...check, linked_source_indexes: [1] })).toBe("ready");
  expect(reviewStatus({ ...section, markdown: "Changed text" }, check)).toBe("checking");
  expect(reviewStatus({ ...section, markdown: "" }, check)).toBe("needs-draft");
});

test("section review starts with one editor and navigation for every draft", () => {
  const sections = [{ task_id: 1, markdown: "First draft content." }, { task_id: 2, markdown: "Second draft content." }];
  const html = renderToStaticMarkup(<SectionReview runId="demo" sections={sections} tasks={[]}
    evidence={[
      { title: "Approved report", url: "https://example.org/report", published_at: "2026-06-20" },
      { title: "Undated report", url: "https://example.org/undated" },
    ]} disabled={false}
    approvalError="" saveStatus="" onEdit={() => {}} onApprove={() => {}} onRegenerate={() => {}} />);
  expect(html).toContain('aria-label="Article sections"');
  expect(html).toContain("First draft content.");
  expect(html).not.toContain("Second draft content.");
  expect(html).toContain("Section 2");
  expect(html).toContain('class="review-regenerate">Regenerate</button>');
  expect(html).toContain("Approved report");
  expect(html).toContain('Source date: <time dateTime="2026-06-20">2026-06-20</time>');
  expect(html).toContain("Date unknown");
  expect(html).toContain('type="checkbox" aria-label="Select citation: Approved report"');
  expect(html).toContain("Insert selected citations");
  expect(html).toContain("0 of 2 sections ready");
});

test("any number of selected sources can be appended without modifying existing text", () => {
  const sources = Array.from({ length: 15 }, (_, index) => ({
    title: `Report [${index}]`, url: `https://example.org/reports/${index}`,
  }));
  const original = "Existing body with [an older citation](https://example.org/old).  \n";
  const amended = appendCitations(original, [...sources, sources[0]]);
  expect(amended.startsWith(original + "\n")).toBe(true);
  expect(amended).toContain("[Report \\[0\\]](<https://example.org/reports/0>)");
  expect(amended.match(/<https:\/\/example\.org\/reports\/\d+>/g)).toHaveLength(15);
  expect(appendCitations(original, [])).toBe(original);
});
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
