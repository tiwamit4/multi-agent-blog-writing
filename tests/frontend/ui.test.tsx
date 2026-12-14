import { expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import App, { groupBlogRuns } from "../../frontend/src/App";
import ArticlePreview from "../../frontend/src/ArticlePreview";
import OutlineEditor from "../../frontend/src/OutlineEditor";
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
  for (const label of ["Blog Writing Agent", "Create a blog", "Past blogs", "Persistent runs", "Gather evidence"]) {
    expect(html).toContain(label);
  }
  expect(html).not.toContain("Usage and performance");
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
