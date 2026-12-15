import { useEffect, useRef, useState } from "react";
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
  rerunStage,
  deleteBlog
} from "./api";
import DiscoveryWorkspace from "./DiscoveryWorkspace";
import HistoryDrawer from "./HistoryDrawer";
import OutlineEditor from "./OutlineEditor";
import PastBlogs from "./PastBlogs";
import StudioMark from "./StudioMark";
import WritingProgress from "./WritingProgress";
import RunDetails from "./RunDetails";
import RerunNotice from "./RerunNotice";
import SectionReview from "./SectionReview";
import SourceDate from "./SourceDate";
import { terminalStatuses, useRunProgress } from "./useRunProgress";
import { clearBlogDrafts, readDraft, saveDraft, type ReviewDraft } from "./reviewDrafts";
import type { EvidenceItem, Plan, ResearchMode, RunSnapshot, SectionDraft } from "./types";

const lastReviewKey = "blog-writer:last-review";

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

export function sectionDraftsFromRun(run: RunSnapshot, saved: SectionDraft[] = []): SectionDraft[] {
  const drafts = new Map((run.current_state.sections ?? []).map(([task_id, markdown]) =>
    [task_id, { task_id, markdown }] as const));
  for (const draft of saved) drafts.set(draft.task_id, draft);
  return run.current_state.plan?.tasks.map(({ id }) => drafts.get(id) ?? { task_id: id, markdown: "" })
    ?? Array.from(drafts.values());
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
  const [researchMode, setResearchMode] = useState<ResearchMode>("auto");
  const [researchDays, setResearchDays] = useState("");
  const [runId, setRunId] = useState("");
  const [run, setRun] = useState<RunSnapshot | null>(null);
  const [error, setError] = useState("");
  const [approvalError, setApprovalError] = useState("");
  const [pollError, setPollError] = useState("");
  const hydratedRunId = useRef<string | null>(null);
  const workspaceRef = useRef<HTMLElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const topicRef = useRef<HTMLTextAreaElement>(null);
  const handledHandoff = useRef(0);
  const [focusBrief, setFocusBrief] = useState(false);
  const [evidence, setEvidence] = useState<EvidenceItem[]>([]);
  const [planJson, setPlanJson] = useState("");
  const [sections, setSections] = useState<SectionDraft[]>([]);
  const [saveStatus, setSaveStatus] = useState("");
  const [resumeId, setResumeId] = useState(() => {
    try { return sessionStorage.getItem(lastReviewKey) || ""; } catch { return ""; }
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
    if (workspace !== "Blog Writer" || handoff.version === handledHandoff.current || busy || isActive) return;
    handledHandoff.current = handoff.version;
    openBrief(handoff.topic, handoff.date);
  }, [workspace, handoff, busy, isActive]);

  useEffect(() => {
    if (!focusBrief || runId) return;
    scrollWorkspaceToStart();
    topicRef.current?.focus({ preventScroll: true });
    setFocusBrief(false);
  }, [focusBrief, runId]);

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
    setAsOf(snapshot.current_state.as_of ?? today());
    setResearchMode(snapshot.current_state.research_mode ?? "auto");
    setResearchDays(snapshot.current_state.requested_recency_days?.toString() ?? "");
    setError("");
    setApprovalError("");
    setPollError("");
  }

  function openReview(snapshot: RunSnapshot) {
    if (snapshot.phase === "finalizing") setResultTab("Preview");
    if (snapshot.run_id !== runId) openRun(snapshot);
    scrollWorkspaceToStart();
  }

  function scrollWorkspaceToStart() {
    const pane = workspaceRef.current;
    if (!pane) return;
    if (getComputedStyle(pane).overflowY === "auto") pane.scrollTo({ top: 0 });
    else pane.scrollIntoView({ block: "start" });
  }

  function openBrief(newTopic = "", newDate = today()) {
    setRun(null);
    setRunId("");
    setResumeId("");
    hydratedRunId.current = null;
    setTopic(newTopic);
    setAsOf(newDate);
    setResearchMode("auto");
    setResearchDays("");
    setEvidence([]);
    setPlanJson("");
    setSections([]);
    setResultTab("Preview");
    setError("");
    setApprovalError("");
    setPollError("");
    setSaveStatus("");
    setFocusBrief(true);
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
    try {
      if (runId) sessionStorage.setItem(lastReviewKey, runId);
      else if (!resumeId) sessionStorage.removeItem(lastReviewKey);
    } catch { /* Optional tab restoration. */ }
  }, [runId, resumeId]);
  useRunProgress(runId, !isActive, setRun, setPollError);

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
      setSections(sectionDraftsFromRun(run, draft && "sections" in draft ? draft.sections : undefined));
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

  async function performAction(action: () => Promise<void>) {
    setError("");
    setApprovalError("");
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
    const result = await startEvidence(topic.trim(), asOf, researchMode,
      researchMode !== "never" && researchDays !== "" ? Number(researchDays) : null);
    setEvidence([]); setPlanJson(""); setSections([]);
    setRun(null);
    setPollError("");
    setRunId(result.run_id);
  }

  async function repeatStage(id: string) {
    const result = await rerunStage(id);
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
    try {
      const result = await approveSections(runId, sections);
      setRun(null);
      setPollError("");
      setRunId(result.run_id);
    } catch (err) {
      setApprovalError(err instanceof Error ? err.message : String(err));
    }
  }

  const brief = <form className="topic-brief" onSubmit={event => {
    event.preventDefault();
    if (!busy && !isActive) void performAction(startRun);
  }}>
    <label className="brief-topic">Topic<textarea ref={topicRef} required value={topic} onChange={event => setTopic(event.target.value)}
      rows={4} placeholder="What would you like to write about?" /></label>
    <fieldset className="brief-options">
      <legend>Research settings</legend>
      <div className="form-columns">
        <label>As-of date<input required value={asOf} type="date" onChange={event => setAsOf(event.target.value)} /></label>
        <label>Web research<select value={researchMode} onChange={event => setResearchMode(event.target.value as ResearchMode)}>
          <option value="auto">Auto</option><option value="always">Always search</option><option value="never">No web search</option>
        </select></label>
        <label>Freshness (days)<input type="number" min={1} max={365} step={1} placeholder="Auto"
          value={researchDays} disabled={researchMode === "never"} onChange={event => setResearchDays(event.target.value)} /></label>
      </div>
    </fieldset>
    <div className="brief-submit"><button type="submit" className="primary" disabled={isActive || busy || !topic.trim()}>Gather evidence</button></div>
  </form>;

  function renderHistory(onSelect: typeof openReview) {
    return <>
        <PastBlogs runs={savedRuns} disabled={isActive || busy} onOpen={onSelect}
          onDelete={item => void removeBlog(item)} />
        <div className="sidebar-group">
          <h3>Workflow history</h3>
          <button disabled={busy} onClick={() => void refreshHistory()}>Refresh history</button>
          {historyError && <p role="alert" className="caption">{historyError}</p>}
          {Array.from(groupBlogRuns(savedRuns), ([id, runs]) => {
            const latest = runs[0];
            const title = latest.current_state.topic || id.slice(0, 8);
            return <details key={id} className="run-group" open={runs.some(item => item.run_id === runId) || undefined}>
              <summary>{title}</summary>
              <div className="phase-list">
                {runs.slice().reverse().map(item => <button key={item.run_id}
                  className="phase-row" aria-current={item.run_id === runId || undefined}
                  disabled={isActive || busy} onClick={() => onSelect(item)}>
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
    </>;
  }

  return (
    <main className="app-shell writer-shell">
      <aside className="sidebar" aria-label="Blog navigation" tabIndex={0}>
        <StudioMark />
        <label>Workspace<select value={workspace} onChange={event => onWorkspace(event.target.value)}>
          <option>Blog Writer</option><option>Topic Discovery</option>
        </select></label>
        {runId && <button className="new-blog" type="button" disabled={busy || isActive}
          onClick={() => openBrief()}><span aria-hidden="true">+</span>{" New article"}</button>}
        <div className="sidebar-history">{renderHistory(openReview)}</div>
      </aside>

      <section className="workspace writing-desk" ref={workspaceRef} aria-labelledby="writer-heading" tabIndex={0}>
        <header className="workspace-heading">
          <h1 id="writer-heading" ref={headingRef} tabIndex={-1}>Blog Writing Agent</h1>
          <HistoryDrawer>{close => renderHistory(snapshot => {
            close();
            openReview(snapshot);
            headingRef.current?.focus({ preventScroll: true });
          })}</HistoryDrawer>
          <WritingProgress run={run} savedRuns={savedRuns} disabled={busy || isActive} onOpen={openReview} />
        </header>
        {!runId && <section className="brief-section"><h2>New article</h2>{brief}</section>}
        {(error || pollError || run?.error) && (
          <div role="alert" className="notice error">{error || pollError || run?.error}</div>
        )}
        <RerunNotice run={run} disabled={busy || isActive} onRerun={id => void performAction(() => repeatStage(id))} />

        {run && !finalMarkdown && <section className="document-heading" aria-label="Current blog">
          <p className="document-status" data-status={run.status}>
            {run.status === "completed" ? "Ready for review" : run.status.replaceAll("_", " ")}
          </p>
          <h2>{plan?.blog_title || run.current_state.topic || topic || "Untitled blog"}</h2>
        </section>}

        {isActive && <div className="notice running" role="status"><span className="spinner" /> {run ? `Running ${run.phase.replaceAll("_", " ")}` : "Loading run"}
          <button disabled={busy} onClick={() => void performAction(async () => { setRun(await cancelRun(runId)); })}>Cancel run</button>
        </div>}

        {(canReviewEvidence || canReviewOutline) && saveStatus &&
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
                      const url = event.target.value;
                      copy[index] = url.trim() === item.url.trim()
                        ? { ...item, url }
                        : { title: item.title, url };
                      editReview({ evidence: copy });
                    }}
                    placeholder="URL"
                  />
                  <button onClick={() => editReview({ evidence: evidence.filter((_, i) => i !== index) })}>
                    Remove
                  </button>
                  {item.url.trim() && <small className="caption source-row-date"><SourceDate date={item.published_at} /></small>}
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

        {canReviewSections && hydratedRunId.current === run.run_id && (
          <SectionReview key={run.run_id} runId={run.run_id} sections={sections}
            tasks={plan?.tasks ?? []} evidence={run.current_state.evidence ?? []}
            initialSection={run.current_state.target_task_id} warning={run.current_state.section_regeneration_warning}
            disabled={busy || isActive} approvalError={approvalError} saveStatus={saveStatus}
            onEdit={section => editReview({ sections: sections.map(item => item.task_id === section.task_id ? section : item) })}
            onRegenerate={taskId => void performAction(() => regenerateSectionStep(taskId))}
            onApprove={() => void performAction(approveSectionsStep)} />
        )}

          </fieldset>}
        {finalMarkdown && (
          <section className="panel full-article">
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

        {run && <RunDetails key={run.run_id} run={run} active={isActive} />}
      </section>
    </main>
  );
}
