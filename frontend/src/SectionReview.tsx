import { useEffect, useRef, useState } from "react";
import { checkSections } from "./api";
import ArticlePreview from "./ArticlePreview";
import ClaimReview from "./ClaimReview";
import SourceDate from "./SourceDate";
import type { EvidenceItem, SectionDraft, SectionReadiness, Task } from "./types";

type ReviewStatus = "needs-draft" | "missing-citation" | "ready" | "checking" | "unavailable";
type DraftCheck = SectionReadiness & { markdown: string };
const labels: Record<ReviewStatus, string> = {
  "needs-draft": "Needs draft",
  "missing-citation": "Missing citation",
  ready: "Ready",
  checking: "Checking",
  unavailable: "Not checked",
};

export function reviewStatus(section: SectionDraft, check?: DraftCheck, unavailable = false): ReviewStatus {
  if (!section.markdown.trim()) return "needs-draft";
  if (!check || check.markdown !== section.markdown) return unavailable ? "unavailable" : "checking";
  if (!check.has_body) return "needs-draft";
  if (check.requires_citations && !check.linked_source_indexes.length) return "missing-citation";
  return "ready";
}

export function appendCitations(markdown: string, sources: EvidenceItem[]): string {
  const uniqueSources = new Map(sources.map(source => [source.url, source]));
  const citations = [...uniqueSources.values()].map(source => {
    const label = source.title.replace(/[\\\[\]]/g, "\\$&").replace(/\s+/g, " ").trim() || "Source";
    const url = source.url.replace(/[\s<>]/g, encodeURIComponent);
    return `[${label}](<${url}>)`;
  });
  if (!citations.length) return markdown;
  const separator = !markdown || markdown.endsWith("\n\n") ? "" : markdown.endsWith("\n") ? "\n" : "\n\n";
  return markdown + separator + citations.join(" ");
}

export default function SectionReview({ runId, sections, tasks, evidence, initialSection, disabled,
  warning, approvalError, saveStatus, onEdit, onRegenerate, onApprove }: {
  runId: string;
  sections: SectionDraft[];
  tasks: Task[];
  evidence: EvidenceItem[];
  initialSection?: number | null;
  disabled: boolean;
  warning?: string;
  approvalError: string;
  saveStatus: string;
  onEdit: (section: SectionDraft) => void;
  onRegenerate: (taskId: number) => void;
  onApprove: () => void;
}) {
  const [selectedId, setSelectedId] = useState(initialSection);
  const [mode, setMode] = useState<"edit" | "preview">("edit");
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [pickedByTask, setPickedByTask] = useState<Record<number, number[]>>({});
  const [checks, setChecks] = useState(new Map<number, DraftCheck>());
  const [failedCheck, setFailedCheck] = useState<{ body: string; retry: number; message: string } | null>(null);
  const [retry, setRetry] = useState(0);
  const editorHeading = useRef<HTMLHeadingElement>(null);
  const checkBody = JSON.stringify({ sections: sections.map(({ task_id, markdown }) => ({ task_id, markdown })) });

  useEffect(() => {
    if (!sections.length) return;
    const controller = new AbortController();
    const { sections: submitted } = JSON.parse(checkBody) as { sections: SectionDraft[] };
    const markdownById = new Map(submitted.map(section => [section.task_id, section.markdown]));
    const timer = setTimeout(async () => {
      try {
        const result = await checkSections(runId, checkBody, controller.signal);
        if (!controller.signal.aborted) {
          setChecks(new Map(result.map(check => [check.task_id, { ...check, markdown: markdownById.get(check.task_id) ?? "" }])));
          setFailedCheck(null);
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setFailedCheck({ body: checkBody, retry, message: error instanceof Error ? error.message : String(error) });
        }
      }
    }, 300);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [checkBody, retry, runId, sections.length]);

  const checkError = failedCheck?.body === checkBody && failedCheck.retry === retry ? failedCheck.message : "";
  const rows = sections.map((section, index) => {
    const task = tasks.find(item => item.id === section.task_id);
    const check = checks.get(section.task_id);
    return { section, index, title: task?.title ?? `Section ${index + 1}`, task,
      status: reviewStatus(section, check, Boolean(checkError)),
      linked: check?.markdown === section.markdown ? check.linked_source_indexes : [] };
  });
  const selected = rows.find(row => row.section.task_id === selectedId) ?? rows[0];
  const ready = rows.filter(row => row.status === "ready").length;
  const blocked = rows.filter(row => row.status === "needs-draft" || row.status === "missing-citation");
  const sources = evidence.map((source, index) => ({ source, index })).filter(({ source }) => /^https?:\/\//i.test(source.url));
  const taskId = selected?.section.task_id;
  const picked = taskId === undefined ? [] : pickedByTask[taskId] ?? [];
  const available = sources.filter(({ index }) => !selected?.linked.includes(index));
  const queued = available.filter(({ index }) => picked.includes(index));
  const allPicked = Boolean(available.length && queued.length === available.length);

  function setPicked(next: number[]) {
    if (taskId !== undefined) setPickedByTask(previous => ({ ...previous, [taskId]: next }));
  }

  function select(row: typeof selected, jump = false) {
    setSelectedId(row.section.task_id);
    setMode("edit");
    setSourcesOpen(row.status === "missing-citation");
    if (jump) editorHeading.current?.focus();
  }

  return <section className="panel section-review" aria-labelledby="section-review-heading">
    <header className="review-heading">
      <h2 id="section-review-heading">Section review</h2>
      {saveStatus && <small className="caption" role="status">{saveStatus}</small>}
    </header>
    {warning && <p role="status" className="notice">{warning}</p>}
    {selected && <div className="review-layout">
      <nav className="review-navigation" aria-label="Article sections">
        <h3>Sections</h3>
        <ol>{rows.map(row => <li key={row.section.task_id}>
          <button type="button" aria-current={selected === row || undefined} onClick={() => select(row)}>
            <span className="review-order">{String(row.index + 1).padStart(2, "0")}</span>
            <span className="review-row-content"><strong>{row.title}</strong>
              <small className="review-state" data-status={row.status}>{labels[row.status]}</small></span>
          </button>
        </li>)}</ol>
      </nav>
      <div className="review-editor">
        <header className="review-editor-heading">
          <div><span className="caption">Section {selected.index + 1} of {rows.length}</span>
            <h3 ref={editorHeading} tabIndex={-1}>{selected.title}</h3></div>
          <button type="button" className="review-regenerate" disabled={disabled}
            onClick={() => onRegenerate(selected.section.task_id)}>Regenerate</button>
        </header>
        <div className="review-toolbar">
          <div className="review-mode" role="group" aria-label="Section view">
            <button type="button" aria-pressed={mode === "edit"} onClick={() => setMode("edit")}>Edit</button>
            <button type="button" aria-pressed={mode === "preview"} onClick={() => setMode("preview")}>Preview</button>
          </div>
          <span className="review-state" data-status={selected.status}>{labels[selected.status]}</span>
        </div>
        {mode === "edit"
          ? <textarea aria-label={`Draft: ${selected.title}`} value={selected.section.markdown}
              placeholder="No draft yet" disabled={disabled}
              onChange={event => onEdit({ ...selected.section, markdown: event.target.value })} />
          : <div className="review-preview">{selected.section.markdown.trim()
              ? <ArticlePreview runId={runId} markdown={selected.section.markdown} />
              : <p className="caption">No draft yet.</p>}</div>}
        {selected.status === "needs-draft" && <p className="review-hint">Add body text or regenerate this section.</p>}
        {selected.status === "missing-citation" && <p className="review-hint">Link an approved source that supports the draft.</p>}
        <ClaimReview key={selected.section.task_id} section={selected.section} onChange={onEdit} />
      </div>
      <aside className="review-sources" aria-label="Approved sources">
        <div className="review-sources-heading"><h3>Approved sources</h3><small>{sources.length}</small></div>
        <button className="review-source-toggle" type="button" aria-expanded={sourcesOpen}
          aria-controls="review-source-list" onClick={() => setSourcesOpen(open => !open)}>
          {sourcesOpen ? "Hide sources" : "Show sources"} ({sources.length})
        </button>
        <div id="review-source-list" data-open={sourcesOpen} className="review-source-list">
          {selected.task?.requires_citations && <p className="caption">{selected.linked.length
            ? "Approved citation linked. Verify that the source supports the claim."
            : "An approved citation is required for this section."}</p>}
          {sources.length ? <>
            <ul className="review-source-options">{sources.map(({ source, index }) => {
            const linked = selected.linked.includes(index);
            const title = source.title || source.url;
            const checked = !linked && picked.includes(index);
            return <li className="review-source-card" data-picked={checked} key={index}>
              <label className="review-source-pick">
                <input type="checkbox" aria-label={`Select citation: ${title}`} checked={checked}
                  disabled={disabled || linked} onChange={event => {
                    setPicked(event.target.checked ? [...picked, index] : picked.filter(item => item !== index));
                  }} />
                <span className="review-source-text">
                  <strong>{title}</strong>
                  <small className="caption">{source.source && `${source.source} / `}<SourceDate date={source.published_at} /></small>
                  {source.snippet && <span className="caption">{source.snippet}</span>}
                  {linked && <small className="review-state" data-status="ready">Citation linked</small>}
                </span>
              </label>
              <a className="review-source-link" href={source.url} target="_blank" rel="noreferrer"
                aria-label={`Open source: ${title}`}>Open source</a>
            </li>;
            })}</ul>
            <div className="review-citation-actions">
              <div>
                <span className="caption" role="status">{queued.length} selected</span>
                <button type="button" disabled={disabled || !available.length}
                  onClick={() => setPicked(allPicked ? [] : available.map(({ index }) => index))}>
                  {allPicked ? "Clear selection" : "Select all"}
                </button>
              </div>
              <button type="button" className="primary" disabled={disabled || !queued.length} onClick={() => {
                onEdit({ ...selected.section, markdown: appendCitations(selected.section.markdown, queued.map(({ source }) => source)) });
                setPicked([]);
              }}>Insert selected citations</button>
            </div>
          </> : <p>No approved sources.</p>}
        </div>
      </aside>
    </div>}
    <footer className="review-approval">
      {approvalError && <p role="alert" className="notice error">{approvalError}</p>}
      {checkError && <p role="alert">Could not check drafts. {checkError} <button type="button" onClick={() => setRetry(n => n + 1)}>Retry checks</button></p>}
      <div className="review-approval-actions">
        <div>
          <strong role="status">{ready} of {rows.length} sections ready</strong>
          {blocked.length > 0 && <button type="button" className="review-next" onClick={() => {
            select(blocked.find(row => row.index > selected.index) ?? blocked[0], true);
          }}>Next blocker ({blocked.length})</button>}
        </div>
        <button type="button" className="primary" disabled={disabled || Boolean(checkError) || !rows.length || ready !== rows.length}
          onClick={onApprove}>Approve and build article</button>
      </div>
    </footer>
  </section>;
}
