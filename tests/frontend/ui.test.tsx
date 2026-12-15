import { expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import App, { groupBlogRuns } from "../../frontend/src/App";
import ArticlePreview from "../../frontend/src/ArticlePreview";
import OutlineEditor from "../../frontend/src/OutlineEditor";
import PastBlogs from "../../frontend/src/PastBlogs";
import RunDetails from "../../frontend/src/RunDetails";
import RerunNotice from "../../frontend/src/RerunNotice";
import WritingProgress, { writingStages } from "../../frontend/src/WritingProgress";
import type { Plan } from "../../frontend/src/types";
import { DiscoveryResults, discoveryPrompt } from "../../frontend/src/DiscoveryWorkspace";
import type { DiscoveryIdea, RunSnapshot } from "../../frontend/src/types";

test("history groups phases by blog identity, not by matching titles", () => {
  const run = (run_id: string, blog_id?: string): RunSnapshot => ({
    run_id, phase: "writing", status: "completed", current_state: { blog_id, topic: "AI" },
    target_word_range: [120, 300], elapsed_seconds: 0, metrics: {}, logs: [], node_counts: {},
  });
  const groups = groupBlogRuns([run("draft", "a"), run("outline", "a"), run("research", "b"), run("legacy")]);
  expect([...groups.keys()]).toEqual(["a", "b", "legacy"]);
  expect(groups.get("a")?.map(item => item.run_id)).toEqual(["draft", "outline"]);
});

test("initial workspace shows blog creation and saved-run controls", () => {
  const html = renderToStaticMarkup(<App />);
  for (const label of ["Blog Writing Agent", "New article", "Past blogs", "Workflow history", "Refresh history", "Gather evidence"]) {
    expect(html).toContain(label);
  }
  expect(html).toContain("Research settings");
  expect(html).not.toContain("Run details");
  expect(html).not.toMatch(/<aside class="sidebar"[^>]*>(?:(?!<\/aside>).)*class="topic-brief"/);
  expect(html).toContain('<section class="brief-section"><h2>New article</h2><form class="topic-brief">');
  expect(html).toMatch(/<header class="workspace-heading">.*<ol class="workflow-track"/);
  expect(html).toContain('<aside class="sidebar" aria-label="Blog navigation" tabindex="0">');
  expect(html).toContain('<section class="workspace writing-desk" aria-labelledby="writer-heading" tabindex="0">');
  expect(html).toContain('class="history-trigger" aria-haspopup="dialog"');
  expect(html).toContain('class="history-drawer" aria-labelledby=');
});

test("run details keep metrics and logs available and open during generation", () => {
  const run: RunSnapshot = {
    run_id: "test", phase: "section_regeneration", status: "running", elapsed_seconds: 2.5,
    target_word_range: [120, 300], current_state: {}, metrics: { input_tokens: 200, llm_calls: 1 },
    logs: ["Draft generation started"], node_counts: {},
  };
  const render = (active: boolean) => renderToStaticMarkup(<RunDetails run={run} active={active} />);
  expect(render(false)).toContain('<details class="run-details"><summary>Run details</summary>');
  const live = render(true);
  expect(live).toContain('<details class="run-details" open="">');
  for (const label of ["section regeneration", "Input tokens", "200", "2.5s", "Execution logs (1)", "Draft generation started"]) {
    expect(live).toContain(label);
  }
});

test("rerun is offered for recoverable stages and disabled while work is active", () => {
  const run: RunSnapshot = {
    run_id: "failed-outline", phase: "planning", status: "failed", elapsed_seconds: 1,
    target_word_range: [120, 300], current_state: {}, metrics: {}, logs: [], node_counts: {},
  };
  const render = (snapshot: RunSnapshot, disabled: boolean) => renderToStaticMarkup(
    <RerunNotice run={snapshot} disabled={disabled} onRerun={() => {}} />,
  );
  expect(render(run, false)).toBe("");
  const retryable = { ...run, rerun_reason: "This stage failed." };
  expect(render(retryable, false)).toContain('>Rerun stage</button>');
  expect(render(retryable, true)).toContain('disabled=""');
});

test("past blogs starts collapsed and offers more after the three newest saved articles", () => {
  const runs = ["Draft article", "Newest article", "Second article", "Third article", "Older article"].map((topic, index): RunSnapshot => ({
    run_id: `article-${index}`, phase: index ? "finalizing" : "writing", status: "completed", elapsed_seconds: 0,
    target_word_range: [120, 300], current_state: { topic, final: index ? "# Published" : undefined },
    metrics: {}, logs: [], node_counts: {},
  }));
  const render = (items: RunSnapshot[]) => renderToStaticMarkup(
    <PastBlogs runs={items} disabled={false} onOpen={() => {}} onDelete={() => {}} />
  );
  const html = render(runs);
  expect(html).toContain('<details class="sidebar-group past-blogs"><summary>Past blogs</summary>');
  expect(Array.from(html.matchAll(/class="history-item">([^<]+)/g), match => match[1])).toEqual([
    "Newest article", "Second article", "Third article",
  ]);
  expect(html).toContain("Show more");
  expect(html).toContain('aria-expanded="false"');
  expect(render(runs.slice(0, 4))).not.toContain("Show more");
  expect(render([])).toContain("No saved blogs found.");
});

test("writing progress ticks only completed stages and keeps the active step visible", () => {
  const run: RunSnapshot = {
    run_id: "test", phase: "evidence", status: "running", elapsed_seconds: 0,
    target_word_range: [120, 300], current_state: {}, metrics: {}, logs: [], node_counts: {},
  };
  const render = (snapshot: RunSnapshot) => renderToStaticMarkup(
    <WritingProgress run={snapshot} savedRuns={[]} disabled={false} onOpen={() => {}} />
  );
  const ticks = (snapshot: RunSnapshot) => Array.from(render(snapshot).matchAll(/data-complete="(true|false)"/g), match => match[1] === "true");
  expect(ticks(run)).toEqual([false, false, false, false]);
  expect(ticks({ ...run, status: "completed" })).toEqual([true, false, false, false]);
  const outline = { ...run, phase: "planning", status: "completed" };
  expect(ticks(outline)).toEqual([true, true, false, false]);
  expect(render(outline)).toContain('aria-current="step" data-complete="true"');
  const plannedSections = { plan: { tasks: [{ id: 1 }, { id: 2 }] } as Plan, sections: [[1, "Draft"], [2, ""]] as [number, string][] };
  expect(ticks({ ...outline, phase: "writing", current_state: plannedSections })).toEqual([true, true, false, false]);
  expect(ticks({ ...outline, phase: "section_regeneration",
    current_state: { ...plannedSections, sections: [[1, "Draft"], [2, "Revised draft"]] } })).toEqual([true, true, true, false]);
  expect(ticks({ ...run, phase: "finalizing", status: "failed" })).toEqual([true, true, true, false]);
  expect(ticks({ ...outline, phase: "finalizing", current_state: { final: "# Article" } })).toEqual([true, true, true, true]);
});

test("workflow navigation selects the latest saved step for the current blog", () => {
  const saved = (run_id: string, phase: string, state: RunSnapshot["current_state"] = {}, status = "completed"): RunSnapshot => ({
    run_id, phase, status, elapsed_seconds: 0, target_word_range: [120, 300],
    current_state: { topic: "Same topic", blog_id: "blog-a", ...state }, metrics: {}, logs: [], node_counts: {},
  });
  const outline = saved("outline", "planning");
  const drafts = saved("revised", "section_regeneration", { plan: { tasks: [{ id: 1 }] } as Plan, sections: [[1, ""]] });
  const article = saved("article", "finalizing", { final: "# Article" });
  const history = [
    saved("other", "evidence", { blog_id: "blog-b" }),
    saved("failed", "writing", {}, "failed"),
    saved("empty-article", "finalizing"), article, drafts, saved("original", "writing"),
    saved("new-outline", "planning"), outline, saved("sources", "evidence"),
  ];
  const stages = writingStages(outline, history);
  expect(stages.map(stage => stage.target?.run_id)).toEqual(["sources", "outline", "revised", "article"]);
  expect(stages.map(stage => stage.done)).toEqual([true, true, false, true]);
  expect(stages.filter(stage => stage.current).map(stage => stage.label)).toEqual(["Outline"]);
  const legacy = saved("legacy", "evidence", { blog_id: undefined });
  expect(writingStages(legacy, history).map(stage => stage.target?.run_id)).toEqual(["legacy", undefined, undefined, undefined]);

  const render = (disabled: boolean) => renderToStaticMarkup(
    <WritingProgress run={outline} savedRuns={[outline, article]} disabled={disabled} onOpen={() => {}} />
  );
  expect(render(false).match(/class="workflow-step" disabled=""/g)).toHaveLength(2);
  expect(render(true).match(/class="workflow-step" disabled=""/g)).toHaveLength(4);
});

test("discovery results show ranked ideas, grounded sources and blog handoff", () => {
  const idea: DiscoveryIdea = { rank: 1, title: "Durable agents", angle: "Recovery patterns", content_gap: "Operational examples",
    why_trending: "Recent releases", score: 88, freshness_score: 90, evidence_score: 85, gap_strength: 80,
    evidence_count: 1, evidence: [{ title: "Primary source", url: "https://example.com/source" }] };
  const run: RunSnapshot = { run_id: "discovery-1", phase: "discovery", status: "completed", elapsed_seconds: 1,
    target_word_range: [120, 300], current_state: { ranked_ideas: [idea], as_of: "2026-10-12" }, metrics: {}, logs: [], node_counts: {} };
  const html = renderToStaticMarkup(<DiscoveryResults run={run} onWrite={() => {}} />);
  expect(html).toContain("Durable agents");
  expect(html).toContain("https://example.com/source");
  expect(html).toContain("Write this topic");
  expect(discoveryPrompt(idea)).toBe(idea.title);
});

test("outline review renders editable plan fields and section options", () => {
  const plan: Plan = {
    blog_title: "A safe <outline>", audience: "Developers", tone: "Practical", blog_kind: "tutorial",
    constraints: ["Use examples"],
    tasks: [{ id: 1, title: "Getting started", goal: "Explain setup", bullets: ["Install", "Run"],
      target_words: 300, tags: ["setup"], requires_research: true, requires_citations: false, requires_code: true }]
  };
  const renderEditor = () => renderToStaticMarkup(<OutlineEditor value={JSON.stringify(plan)} wordRange={[120, 300]} onChange={() => {}} />);
  const html = renderEditor();
  expect(html).toContain("A safe &lt;outline&gt;");
  expect(html).toContain('value="300"');
  expect(html).toContain("Getting started");
  expect(html).toContain("Citations");
  expect(html).not.toContain("code-editor");
  expect(html).toContain('min="120"');
  expect(html).toContain('max="300"');
  for (const words of [98, 99, 100, 301]) {
    plan.tasks[0].target_words = words;
    expect(renderEditor()).toContain("Section 1: enter a whole number from 120 to 300.");
  }
});

test("article preview renders Markdown and serves local images through the run API", () => {
  const html = renderToStaticMarkup(<ArticlePreview runId="run-1" markdown={
    "# A blog\n\n![Diagram](output/images/a_blog/blog123/diagram.png)\n\n| Step | Result |\n| --- | --- |\n| One | Done |"
  } />);
  expect(html).toContain("<h1>A blog</h1>");
  expect(html).toContain("/api/runs/run-1/image?path=output%2Fimages%2Fa_blog%2Fblog123%2Fdiagram.png");
  expect(html).toContain("<table>");
});
