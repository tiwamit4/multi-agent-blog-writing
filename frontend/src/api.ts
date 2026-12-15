import type { EvidenceItem, Plan, ResearchMode, RunProgress, RunSnapshot, SectionDraft, SectionReadiness } from "./types";

const API_BASE = "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {})
    },
    ...init
  });
  if (!response.ok) {
    let detail = await response.text();
    try {
      const body = JSON.parse(detail);
      if (typeof body?.detail === "string") detail = body.detail;
    } catch { /* Non-JSON proxy errors already contain displayable text. */ }
    throw new Error(detail || `Request failed with ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export function startEvidence(topic: string, asOf: string, researchMode: ResearchMode, days: number | null) {
  return request<{ run_id: string; phase: string; status: string }>("/runs/evidence", {
    method: "POST",
    body: JSON.stringify({ topic, as_of: asOf, research_mode: researchMode, recency_days: days })
  });
}

export function getRun(runId: string) {
  return request<RunSnapshot>(`/runs/${runId}`);
}

export function getRunProgress(runId: string, after: number, signal: AbortSignal) {
  return request<RunProgress>(`/runs/${encodeURIComponent(runId)}/progress?after=${after}`, { signal });
}

export function approveSources(runId: string, evidence: EvidenceItem[]) {
  return request<{ run_id: string; phase: string; status: string }>(
    `/runs/${runId}/approve-sources`,
    {
      method: "POST",
      body: JSON.stringify({ evidence })
    }
  );
}

export function approveOutline(runId: string, plan: Plan) {
  return request<{ run_id: string; phase: string; status: string }>(
    `/runs/${runId}/approve-outline`,
    {
      method: "POST",
      body: JSON.stringify({ plan })
    }
  );
}

export function regenerateSection(
  runId: string,
  targetTaskId: number,
  sections: SectionDraft[]
) {
  return request<{ run_id: string; phase: string; status: string }>(
    `/runs/${runId}/regenerate-section`,
    {
      method: "POST",
      body: JSON.stringify({ target_task_id: targetTaskId, sections: sections.map(({ task_id, markdown }) => ({ task_id, markdown })) })
    }
  );
}

export function approveSections(runId: string, sections: SectionDraft[]) {
  return request<{ run_id: string; phase: string; status: string }>(
    `/runs/${runId}/approve-sections`,
    {
      method: "POST",
      body: JSON.stringify({ sections: sections.map(({ task_id, markdown }) => ({ task_id, markdown })) })
    }
  );
}

export function checkSections(runId: string, body: string, signal: AbortSignal) {
  return request<SectionReadiness[]>(`/runs/${encodeURIComponent(runId)}/check-sections`, {
    method: "POST", body, signal
  });
}

export function listRuns() {
  return request<RunSnapshot[]>("/runs?limit=50");
}

export function startDiscovery(seedTopic: string, asOf: string, lookbackDays: number, maxIdeas: number) {
  return request<{ run_id: string; phase: string; status: string }>("/runs/discovery", {
    method: "POST",
    body: JSON.stringify({ seed_topic: seedTopic, as_of: asOf, lookback_days: lookbackDays, max_ideas: maxIdeas })
  });
}

export function cancelRun(runId: string) {
  return request<RunSnapshot>(`/runs/${runId}/cancel`, { method: "POST" });
}

export function rerunStage(runId: string) {
  return request<{ run_id: string; phase: string; status: string }>(
    `/runs/${encodeURIComponent(runId)}/rerun`, { method: "POST" },
  );
}

export function deleteBlog(runId: string) {
  return request<{ deleted_runs: number }>(`/runs/${runId}/blog`, { method: "DELETE" });
}

export function deleteDiscoveryRun(runId: string) {
  return request<{ deleted_runs: number }>(`/runs/${encodeURIComponent(runId)}/discovery`, { method: "DELETE" });
}
