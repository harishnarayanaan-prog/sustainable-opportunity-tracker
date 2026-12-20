import type {
  DashboardStats,
  ImportReport,
  Opportunity,
  PipelineStatus,
  RankedOpportunity,
  UserProfile,
} from "./types";

const BASE = "/api";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      if (errBody && typeof errBody.detail === "string") {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () =>
    requestJson<{ status: string; offline: boolean; has_sample_data: boolean; data?: string }>(
      `${BASE}/health`
    ),
  listOpportunities: (params: URLSearchParams) =>
    requestJson<{ items: Opportunity[]; total: number; page: number; page_size: number; data?: string }>(
      `${BASE}/opportunities?${params.toString()}`
    ),
  rank: () =>
    requestJson<{ profile: UserProfile; items: RankedOpportunity[]; data?: string }>(
      `${BASE}/rank?profile_id=1`
    ),
  getProfile: () =>
    requestJson<{ profile: UserProfile; data?: string }>(`${BASE}/profile?profile_id=1`),
  updateProfile: (profile: UserProfile) =>
    requestJson<{ profile: UserProfile; data?: string }>(`${BASE}/profile?profile_id=1`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    }),
  getPipeline: () =>
    requestJson<{ items: Opportunity[]; data?: string }>(`${BASE}/pipeline`),
  transitionPipeline: (oppId: number, toStatus: PipelineStatus, notes = "") =>
    requestJson<{ opportunity: Opportunity; data?: string }>(
      `${BASE}/pipeline/${oppId}/transition`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ to_status: toStatus, notes }),
      }
    ),
  dashboardStats: () => requestJson<DashboardStats>(`${BASE}/dashboard/stats`),
  importFile: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return requestJson<ImportReport>(`${BASE}/import`, { method: "POST", body: form });
  },
};
