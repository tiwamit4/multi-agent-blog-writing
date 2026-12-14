import type { EvidenceItem, SectionDraft } from "./types";

export type ReviewDraft = { evidence: EvidenceItem[] } | { planJson: string } | { sections: SectionDraft[] };
const prefix = (blogId: string) => "blog-writer:review:v1:" + encodeURIComponent(blogId) + ":";

export function saveDraft(storage: Storage, blogId: string, runId: string, draft: ReviewDraft) {
  storage.setItem(prefix(blogId) + runId, JSON.stringify(draft));
}

export function readDraft(storage: Storage, blogId: string, runId: string): ReviewDraft | null {
  const raw = storage.getItem(prefix(blogId) + runId);
  if (raw === null) return null;
  const draft = JSON.parse(raw);
  if (record(draft) && Object.keys(draft).length === 1) {
    if (Array.isArray(draft.evidence) && draft.evidence.every(e => record(e) &&
      typeof e.title === "string" && typeof e.url === "string" &&
      ["source", "snippet", "published_at"].every(k => e[k] == null || typeof e[k] === "string"))) {
      return { evidence: draft.evidence };
    }
    if (Array.isArray(draft.sections) && draft.sections.every(s => record(s) &&
      Number.isInteger(s.task_id) && typeof s.markdown === "string" && (s.claim_reviews === undefined ||
        (record(s.claim_reviews) && Object.values(s.claim_reviews).every(v => v === "verified" || v === "needs-evidence"))))) {
      return { sections: draft.sections };
    }
    if (typeof draft.planJson === "string" && editablePlan(JSON.parse(draft.planJson))) return { planJson: draft.planJson };
  }
  throw new Error("Invalid stored review draft");
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function strings(value: unknown) {
  return Array.isArray(value) && value.every(item => typeof item === "string");
}

// Check editor shape, not submission rules: incomplete human edits are valid drafts.
function editablePlan(plan: unknown) {
  return record(plan) && ["blog_title", "audience", "tone", "blog_kind"].every(k => typeof plan[k] === "string") &&
    strings(plan.constraints) && Array.isArray(plan.tasks) && plan.tasks.every(t => record(t) &&
      Number.isInteger(t.id) && typeof t.title === "string" && typeof t.goal === "string" &&
      Number.isFinite(t.target_words) && strings(t.bullets) && strings(t.tags) &&
      ["requires_research", "requires_citations", "requires_code"].every(k => typeof t[k] === "boolean"));
}

export function clearBlogDrafts(storage: Storage, blogId: string) {
  for (let i = storage.length - 1; i >= 0; i--) {
    const key = storage.key(i);
    if (key?.startsWith(prefix(blogId))) storage.removeItem(key);
  }
}
