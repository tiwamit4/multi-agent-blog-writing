import { expect, test } from "bun:test";
import { saveDraft, readDraft, clearBlogDrafts } from "../../frontend/src/reviewDrafts";

test("review edits round-trip per run and deletion is scoped to the blog", () => {
  const rows = new Map<string, string>();
  const storage: Storage = {
    get length() { return rows.size; },
    key: i => [...rows.keys()][i] ?? null,
    getItem: k => rows.get(k) ?? null,
    setItem: (k, v) => { rows.set(k, v); },
    removeItem: k => { rows.delete(k); },
    clear: () => rows.clear(),
  };
  const draft = { sections: [{ task_id: 3, markdown: "Human edit" }] };
  saveDraft(storage, "a", "writing", draft);
  saveDraft(storage, "a", "planning", { planJson: "{}" });
  saveDraft(storage, "ab", "evidence", { evidence: [] });
  expect(readDraft(storage, "a", "writing")).toEqual(draft);
  expect(() => readDraft(storage, "a", "planning")).toThrow();
  saveDraft(storage, "a", "planning", { planJson: "broken json" });
  expect(() => readDraft(storage, "a", "planning")).toThrow();
  expect(readDraft(storage, "a", "regeneration")).toBeNull();
  clearBlogDrafts(storage, "a");
  expect(storage.length).toBe(1);
  expect(readDraft(storage, "ab", "evidence")).toEqual({ evidence: [] });
});
