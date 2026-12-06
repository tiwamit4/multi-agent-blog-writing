import type { EvidenceItem, SectionDraft } from "./types";

export type ReviewDraft = { evidence: EvidenceItem[] } | { planJson: string } | { sections: SectionDraft[] };
const prefix = (blogId: string) => "blog-writer:review:v1:" + encodeURIComponent(blogId) + ":";

export function saveDraft(storage: Storage, blogId: string, runId: string, draft: ReviewDraft) {
  storage.setItem(prefix(blogId) + runId, JSON.stringify(draft));
}

export function readDraft(storage: Storage, blogId: string, runId: string): ReviewDraft | null {
  return JSON.parse(storage.getItem(prefix(blogId) + runId) ?? "null");
}

export function clearBlogDrafts(storage: Storage, blogId: string) {
  for (let i = storage.length - 1; i >= 0; i--) {
    const key = storage.key(i);
    if (key?.startsWith(prefix(blogId))) storage.removeItem(key);
  }
}
