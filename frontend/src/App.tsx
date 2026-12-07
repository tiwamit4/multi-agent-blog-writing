import { useEffect, useMemo, useRef, useState } from "react";
import ArticlePreview from "./ArticlePreview";
import {
  approveOutline,
  approveSections,
  approveSources,
  getRun,
  regenerateSection,
  startEvidence,
  listRuns,
  cancelRun,
  deleteBlog
} from "./api";
import DiscoveryWorkspace from "./DiscoveryWorkspace";
import OutlineEditor from "./OutlineEditor";
import StudioMark from "./StudioMark";
import { clearBlogDrafts, readDraft, saveDraft, type ReviewDraft } from "./reviewDrafts";
import type { EvidenceItem, Plan, RunSnapshot, SectionDraft } from "./types";

const terminalStatuses = new Set(["completed", "cancelled", "failed", "interrupted"]);

export function groupBlogRuns(runs: RunSnapshot[]) {
  const groups = new Map<string, RunSnapshot[]>();
  for (const run of runs) {
    const id = run.current_state.blog_id || run.run_id;
    const group = groups.get(id);
    if (group) group.push(run);
    else groups.set(id, [run]);
  }
  return groups;
}

function today() {
  return new Date().toISOString().slice(0, 10);
}

function sectionDraftsFromRun(run: RunSnapshot | null): SectionDraft[] {
  return (run?.current_state.sections ?? []).map(([taskId, markdown]) => ({
    task_id: taskId,
    markdown
  }));
}

export default function App() {
  const [workspace, setWorkspace] = useState("Blog Writer");
  const [handoff, setHandoff] = useState({ topic: "", date: "", version: 0 });
  return <>
    <div hidden={workspace !== "Blog Writer"}><BlogWriterApp workspace={workspace} onWorkspace={setWorkspace} handoff={handoff} /></div>
    <div hidden={workspace !== "Topic Discovery"}><DiscoveryWorkspace onWorkspace={setWorkspace} onWrite={(topic, date) => {
      setHandoff(previous => ({ topic, date, version: previous.version + 1 }));
      setWorkspace("Blog Writer");
    }} /></div>
  </>;
}

function BlogWriterApp({ workspace, onWorkspace, handoff }: {
  workspace: string; onWorkspace: (value: string) => void;
  handoff: { topic: string; date: string; version: number };
}) {
  const [savedRuns, setSavedRuns] = useState<RunSnapshot[]>([]);
  const [historyError, setHistoryError] = useState("");
  const [resultTab, setResultTab] = useState("Preview");
  const [busy, setBusy] = useState(false);
  const [topic, setTopic] = useState("");
  const [asOf, setAsOf] = useState(today());
  const [runId, setRunId] = useState("");
  const [run, setRun] = useState<RunSnapshot | null>(null);
  const [error, setError] = useState("");
  const [pollError, setPollError] = useState("");
  const hydratedRunId = useRef<string | null>(null);
  const [evidence, setEvidence] = useState<EvidenceItem[]>([]);
  const [planJson, setPlanJson] = useState("");
  const [sections, setSections] = useState<SectionDraft[]>([]);
  const [saveStatus, setSaveStatus] = useState("");
  const [resumeId, setResumeId] = useState(() => {
    try { return sessionStorage.getItem("blog-writer:last-review") || ""; } catch { return ""; }
  });
  useEffect(() => {
    if (!resumeId || runId) return;
    let cancelled = false;
    getRun(resumeId).then(snapshot => { if (!cancelled) openRun(snapshot); })
      .catch(() => { if (!cancelled) setResumeId(""); });
    return () => { cancelled = true; };
  }, [resumeId, runId]);

  function editReview(draft: ReviewDraft) {
    if (!run) return;
    if ("evidence" in draft) setEvidence(draft.evidence);
    if ("planJson" in draft) setPlanJson(draft.planJson);
    if ("sections" in draft) setSections(draft.sections);
    try {
      saveDraft(localStorage, run.current_state.blog_id || run.run_id, run.run_id, draft);
      setSaveStatus("Saved in this browser");
    } catch { setSaveStatus("Unsaved changes: browser storage is unavailable."); }
  }
  const isActive = Boolean(runId && (!run || run.run_id !== runId || !terminalStatuses.has(run.status)));

  useEffect(() => {
    if (handoff.version) { setTopic(handoff.topic); setAsOf(handoff.date); }
  }, [handoff]);

  async function refreshHistory() {
    try { setSavedRuns((await listRuns()).filter(item => item.phase !== "discovery")); setHistoryError(""); }
    catch { setHistoryError("Could not load saved runs. Check that the API is running."); }
  }

  useEffect(() => { void refreshHistory(); }, [run?.status]);

  function openRun(snapshot: RunSnapshot) {
    hydratedRunId.current = null;
    setRun(snapshot);
    setRunId(snapshot.run_id);
    setTopic(snapshot.current_state.topic ?? "");
    setError("");
    setPollError("");
  }

  async function removeBlog(snapshot: RunSnapshot) {
    const title = snapshot.current_state.plan?.blog_title ?? snapshot.current_state.topic ?? "this blog";
    if (!window.confirm(`Delete "${title}" and all its saved runs, article, and images? This cannot be undone.`)) return;
    await performAction(async () => {
      await deleteBlog(snapshot.run_id);
      setResumeId("");
      try { clearBlogDrafts(localStorage, snapshot.current_state.blog_id || snapshot.run_id); } catch { /* Storage may be disabled. */ }
      if (run && run.current_state.blog_id === snapshot.current_state.blog_id) {
        setRun(null);
        setRunId("");
        setEvidence([]);
        setPlanJson("");
        setSections([]);
      }
      setSavedRuns(previous => previous.filter(item => item.current_state.blog_id !== snapshot.current_state.blog_id));
      await refreshHistory();
    });
  }

  useEffect(() => {
    if (runId) {
      try { sessionStorage.setItem("blog-writer:last-review", runId); } catch { /* Optional tab restoration. */ }
    }
    if (!runId) return;
    if (run?.run_id === runId && terminalStatuses.has(run.status)) return;
    let stopped = false;

    async function poll() {
      try {
        const snapshot = await getRun(runId);
        if (stopped) return;
        setRun(snapshot);
        setPollError("");
      } catch (err) {
        if (!stopped) setPollError(err instanceof Error ? err.message : String(err));
      }
    }

    poll();
    const timer = window.setInterval(poll, 1500);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [runId, run?.run_id, run?.status]);

  useEffect(() => {
    if (!run || run.status !== "completed" || hydratedRunId.current === run.run_id) return;
    hydratedRunId.current = run.run_id;
    let draft: ReviewDraft | null = null;
    setSaveStatus("");
    try {
      draft = readDraft(localStorage, run.current_state.blog_id || run.run_id, run.run_id);
      if (draft) setSaveStatus("Saved in this browser");
    } catch { setSaveStatus("Could not load the saved draft. Showing the server copy."); }
    if (run.phase === "evidence") {
      setEvidence(draft && "evidence" in draft ? draft.evidence : run.current_state.evidence ?? []);
    }
    if (run.phase === "planning" && run.current_state.plan) {
      setPlanJson(draft && "planJson" in draft ? draft.planJson : JSON.stringify(run.current_state.plan, null, 2));
    }
    if (["writing", "section_regeneration"].includes(run.phase)) {
      setSections(draft && "sections" in draft ? draft.sections : sectionDraftsFromRun(run));
    }
  }, [run]);

  const canReviewEvidence = run?.phase === "evidence" && run.status === "completed";
  const canReviewOutline = run?.phase === "planning" && run.status === "completed";
  const canReviewSections =
    (run?.phase === "writing" || run?.phase === "section_regeneration") &&
    run.status === "completed";
  const finalMarkdown = run?.current_state.final ?? "";
  const finalRunId = run?.run_id ?? "";
  const plan = run?.current_state.plan ?? null;
  const tasksById = useMemo(() => {
    const entries = (plan?.tasks ?? []).map((task) => [task.id, task.title] as const);
    return new Map(entries);
  }, [plan]);

  async function performAction(action: () => Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally { setBusy(false); }
  }

  async function startRun() {
    if (!topic.trim()) {
      setError("Enter a topic first.");
      return;
    }
    const result = await startEvidence(topic.trim(), asOf);
    setEvidence([]); setPlanJson(""); setSections([]);
    setRun(null);
    setPollError("");
    setRunId(result.run_id);
  }

  async function approveEvidenceStep() {
    const kept = evidence.filter((item) => item.title.trim() && item.url.trim());
    const result = await approveSources(runId, kept);
    setRun(null);
    setPollError("");
    setRunId(result.run_id);
  }

  async function approveOutlineStep() {
    const parsedPlan = JSON.parse(planJson) as Plan;
    const result = await approveOutline(runId, parsedPlan);
    setRun(null);
    setPollError("");
    setRunId(result.run_id);
  }

  async function regenerateSectionStep(taskId: number) {
    const result = await regenerateSection(runId, taskId, sections);
    setRun(null);
    setPollError("");
    setRunId(result.run_id);
  }

  async function approveSectionsStep() {
    const result = await approveSections(runId, sections);
    setRun(null);
    setPollError("");
    setRunId(result.run_id);
  }

  const brief = <form className="topic-brief" onSubmit={event => {
    event.preventDefault();
    if (!busy && !isActive) void performAction(startRun);
  }}>
    <label>Topic<textarea required value={topic} onChange={event => setTopic(event.target.value)}
      rows={4} placeholder="What would you like to write about?" /></label>
    <div className="brief-actions"><label>As-of date<input required value={asOf} type="date"
      onChange={event => setAsOf(event.target.value)} /></label>
      <button type="submit" className="primary" disabled={isActive || busy || !topic.trim()}>Gather evidence</button>
    </div>
  </form>;

  return (
    <main className="app-shell writer-shell">
      <aside className="sidebar">
        <StudioMark />
        <label>Workspace<select value={workspace} onChange={event => onWorkspace(event.target.value)}>
          <option>Blog Writer</option><option>Topic Discovery</option>
        </select></label>
        {runId && <details className="new-brief" open={Boolean(handoff.version) || undefined}>
          <summary>Create a blog</summary>{brief}
        </details>}
        <div className="sidebar-group">
          <h3>Past blogs</h3>
          {savedRuns.some(item => item.current_state.final) ? savedRuns.filter(item => item.current_state.final).map(item => (
            <div className="saved-blog-row" key={item.run_id}>
              <button className="history-item" disabled={isActive || busy} onClick={() => openRun(item)}>{item.current_state.plan?.blog_title ?? item.current_state.topic ?? "Saved blog"}</button>
              <button className="delete-button" type="button" aria-label={`Delete ${item.current_state.plan?.blog_title ?? item.current_state.topic ?? "saved blog"}`} disabled={isActive || busy} onClick={() => void removeBlog(item)}>Delete</button>
            </div>
          )) : <p className="caption">No saved blogs found.</p>}
        </div>
        <div className="sidebar-group">
          <h3>Persistent runs</h3>
          <button disabled={busy} onClick={() => void refreshHistory()}>Refresh runs</button>
          {historyError && <p role="alert" className="caption">{historyError}</p>}
          {Array.from(groupBlogRuns(savedRuns), ([id, runs]) => {
            const latest = runs[0];
            const title = latest.current_state.topic || id.slice(0, 8);
            return <details key={id} className="run-group" open={runs.some(item => item.run_id === runId) || undefined}>
              <summary>{title}</summary>
              <div className="phase-list">
                {runs.slice().reverse().map(item => <button key={item.run_id}
                  className="phase-row" aria-current={item.run_id === runId || undefined}
                  disabled={isActive || busy} onClick={() => openRun(item)}>
                  <span>{item.phase.replaceAll("_", " ")}</span><small>{item.status}</small>
                </button>)}
                {runs.every(item => terminalStatuses.has(item.status)) &&
                  <button className="delete-button" disabled={busy || isActive}
                    aria-label={`Delete blog: ${title}`} onClick={() => void removeBlog(latest)}>Delete blog</button>}
              </div>
            </details>;
          })}
          {!savedRuns.length && !historyError && <p className="caption">No saved runs yet.</p>}
        </div>
        {runId && (
          <div className="run-meta">
            <span>Run</span>
            <code>{runId.slice(0, 8)}</code>
          </div>
        )}
      </aside>

      <section className="workspace">
        <header className="workspace-heading"><h1>Blog Writing Agent</h1></header>
        <ol className="workflow-track" aria-label="Writing progress">
          {["Evidence", "Outline", "Sections", "Article"].map((label, index) => {
            const phase = run?.phase;
            const stage = phase === "finalizing" ? 3 : phase === "writing" || phase === "section_regeneration" ? 2 : phase === "planning" ? 1 : 0;
            return <li key={label} aria-current={stage === index ? "step" : undefined}
              className={index < stage ? "finished" : undefined}><span>{String(index + 1).padStart(2, "0")}</span>{label}</li>;
          })}
        </ol>
        {!runId && <section className="brief-section"><h2>Create a blog</h2>{brief}</section>}
        {(error || pollError || run?.error) && (
          <div role="alert" className="notice error">{error || pollError || run?.error}</div>
        )}

        {run && <div className="status-bar">
          <div>
            <span className="label">Phase</span>
            <strong>{run?.phase ?? "idle"}</strong>
          </div>
          <div>
            <span className="label">Status</span>
            <strong>{run?.status ?? "ready"}</strong>
          </div>
          <div>
            <span className="label">Elapsed</span>
            <strong>{run ? `${run.elapsed_seconds.toFixed(1)}s` : "0.0s"}</strong>
          </div>
        </div>}

        {isActive && <div className="notice running" role="status"><span className="spinner" /> {run ? `Running ${run.phase.replaceAll("_", " ")}` : "Loading run"}
          <button disabled={busy} onClick={() => void performAction(async () => { setRun(await cancelRun(runId)); })}>Cancel run</button>
        </div>}

        {(canReviewEvidence || canReviewOutline || canReviewSections) && saveStatus &&
          <p role="status" className="caption">{saveStatus}</p>}
        {(canReviewEvidence || canReviewOutline || canReviewSections) &&
          <fieldset className="review-fields" aria-label="Review edits" disabled={busy || isActive}>
        {canReviewEvidence && (
          <section className="panel">
            <header>
              <h2>Human Evidence Review</h2>
              <button onClick={() => editReview({ evidence: [...evidence, { title: "", url: "" }] })}>
                Add source
              </button>
            </header>
            <div className="source-grid">
              {evidence.map((item, index) => (
                <div className="source-row" key={index}>
                  <input
                    value={item.title}
                    onChange={(event) => {
                      const copy = [...evidence];
                      copy[index] = { ...item, title: event.target.value };
                      editReview({ evidence: copy });
                    }}
                    placeholder="Title"
                  />
                  <input
                    value={item.url}
                    onChange={(event) => {
                      const copy = [...evidence];
                      copy[index] = { ...item, url: event.target.value };
                      editReview({ evidence: copy });
                    }}
                    placeholder="URL"
                  />
                  <button onClick={() => editReview({ evidence: evidence.filter((_, i) => i !== index) })}>
                    Remove
                  </button>
                </div>
              ))}
            </div>
            <button className="primary" disabled={busy || isActive} onClick={() => void performAction(approveEvidenceStep)}>
              2. Approve sources and generate outline
            </button>
          </section>
        )}

        {canReviewOutline && (
          <section className="panel">
            <header>
              <h2>Human Outline Review</h2>
            </header>
            <form onSubmit={event => { event.preventDefault(); void performAction(approveOutlineStep); }}>
              <OutlineEditor value={planJson} onChange={planJson => editReview({ planJson })} wordRange={run.target_word_range} />
              <button type="submit" className="primary" disabled={!planJson || busy || isActive}>
                3. Write section drafts
              </button>
            </form>
          </section>
        )}

        {canReviewSections && (
          <section className="panel">
            <header>
              <h2>Human Section Review</h2>
            </header>
            {sections.map((section, index) => (
              <div className="section-editor" key={section.task_id}>
                <div className="section-title">
                  <strong>{tasksById.get(section.task_id) ?? `Section ${section.task_id}`}</strong>
                  <button disabled={busy || isActive} onClick={() => void performAction(() => regenerateSectionStep(section.task_id))}>
                    Regenerate
                  </button>
                </div>
                <textarea
                  value={section.markdown}
                  rows={10}
                  onChange={(event) => {
                    const copy = [...sections];
                    copy[index] = { ...section, markdown: event.target.value };
                    editReview({ sections: copy });
                  }}
                />
                <details>
                  <summary>Approved sources{plan?.tasks.find(task => task.id === section.task_id)?.requires_citations ? " (citation required)" : ""}</summary>
                  {!(run.current_state.evidence ?? []).some(item => /^https?:\/\//i.test(item.url)) &&
                    <p className="caption">No approved sources. Reopen Evidence to add a source and generate a revised outline.</p>}
                  {(run.current_state.evidence ?? []).filter(item => /^https?:\/\//i.test(item.url)).map((item, sourceIndex) =>
                    <div className="section-title" key={sourceIndex}>
                      <a href={item.url} target="_blank" rel="noreferrer">{item.title || item.url}</a>
                      <button type="button" onClick={() => {
                        const label = item.title.replace(/[\\\[\]]/g, "\\$&") || "Source";
                        const citation = `[${label}](<${item.url.replace(/>/g, "%3E")}>)`;
                        editReview({ sections: sections.map((s, i) => i === index
                          ? { ...s, markdown: s.markdown.trimEnd() + "\n\n" + citation } : s) });
                      }}>Insert citation</button>
                    </div>)}
                </details>
              </div>
            ))}
            <button className="primary" disabled={busy || isActive} onClick={() => void performAction(approveSectionsStep)}>
              4. Approve sections and build final article
            </button>
          </section>
        )}

          </fieldset>}
        {run && <section className="panel"><h2>Usage and performance</h2><div className="metrics-grid">
          {[ ["Input tokens", Number(run.metrics.input_tokens ?? 0).toLocaleString()], ["Output tokens", Number(run.metrics.output_tokens ?? 0).toLocaleString()], ["LLM calls", String(run.metrics.llm_calls ?? 0)], ["Elapsed", `${run.elapsed_seconds.toFixed(1)}s`] ].map(([label, value]) => <div key={label}><span className="label">{label}</span><strong>{value}</strong></div>)}
        </div><p className="caption">Metrics for this phase.</p></section>}

        {finalMarkdown && (
          <section className="panel">
            <header>
              <h2>Generated blog</h2>
              <div className="result-actions"><button onClick={() => {
                const url = URL.createObjectURL(new Blob([finalMarkdown], { type: "text/markdown;charset=utf-8" }));
                const link = document.createElement("a"); link.href = url; link.download = "article.md"; link.click();
                setTimeout(() => URL.revokeObjectURL(url), 1000);
              }}>Download Markdown</button>
              <a className="button-link" href={`/api/runs/${encodeURIComponent(finalRunId)}/bundle`} download>Download ZIP</a></div>
            </header>
            <div className="tabs" role="tablist" aria-label="Blog results">
              {["Preview", "Markdown", "Plan", "Evidence"].map(tab => <button key={tab} role="tab" aria-selected={resultTab === tab} onClick={() => setResultTab(tab)}>{tab}</button>)}
            </div>
            {resultTab === "Preview" && <ArticlePreview markdown={finalMarkdown} runId={finalRunId} />}
            {resultTab === "Markdown" && <pre className="markdown-preview">{finalMarkdown}</pre>}
            {resultTab === "Plan" && <pre>{JSON.stringify(plan, null, 2)}</pre>}
            {resultTab === "Evidence" && <ul>{(run?.current_state.evidence ?? []).map((item, index) => <li key={index}><a href={/^https?:\/\//i.test(item.url) ? item.url : undefined} target="_blank" rel="noreferrer">{item.title}</a></li>)}</ul>}
          </section>
        )}

        {run?.logs?.length ? (
          <details className="panel log-panel">
            <summary>Execution logs</summary>
            <pre>{run.logs.slice(-20).join("\n\n")}</pre>
          </details>
        ) : null}
      </section>
    </main>
  );
}
