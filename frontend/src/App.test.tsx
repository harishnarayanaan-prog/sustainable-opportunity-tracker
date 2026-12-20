import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { DashboardStats, Opportunity, RankedOpportunity, UserProfile } from "./types";

const mockOpps: Opportunity[] = [
  {
    id: 1,
    title: "Solar Microgrid Fellowship",
    organisation: "Verdant Horizon",
    type: "fellowship",
    description: "Rural solar battery fellowship.",
    topic_tags: ["clean-energy", "climate"],
    region: "global",
    eligibility_tags: ["undergraduate"],
    award_value: 15000,
    currency: "USD",
    award_value_usd_equiv: 15000,
    effort_hours_estimate: 12,
    deadline: "2026-07-01T00:00:00Z",
    is_rolling: false,
    url: "https://example.invalid/1",
    source: "synthetic-sample",
    is_sample: true,
    pipeline_status: "saved",
    pipeline_notes: "",
    follow_up_date: null,
  },
  {
    id: 2,
    title: "<script>alert('xss')</script> Grant",
    organisation: "BlueCanopy",
    type: "grant",
    description: "Circular water project.",
    topic_tags: ["water"],
    region: "europe",
    eligibility_tags: ["all"],
    award_value: 5000,
    currency: "EUR",
    award_value_usd_equiv: 5400,
    effort_hours_estimate: 8,
    deadline: null,
    is_rolling: true,
    url: "https://example.invalid/2",
    source: "synthetic-sample",
    is_sample: true,
    pipeline_status: null,
    pipeline_notes: "",
    follow_up_date: null,
  },
];

const mockProfile: UserProfile = {
  id: 1,
  name: "Student Profile",
  interest_tags: { "clean-energy": 1.0, climate: 0.8 },
  career_stage: "undergraduate",
  region: "global",
  weekly_available_hours: 10,
  preferred_types: ["fellowship", "grant"],
  weights: {
    topic_fit: 0.35,
    eligibility_match: 0.22,
    deadline_urgency: 0.12,
    effort_fit: 0.18,
    value: 0.05,
    type_preference: 0.08,
  },
};

const mockRanked: RankedOpportunity[] = [
  {
    opportunity: mockOpps[0],
    total_score: 0.88,
    eligible: true,
    excluded_reason: null,
    criteria: [
      { criterion: "topic_fit", raw_score: 1.0, weight: 0.35, contribution: 0.35, detail: "Matched 2/2" },
      { criterion: "eligibility_match", raw_score: 1.0, weight: 0.22, contribution: 0.22, detail: "Eligible" },
      { criterion: "deadline_urgency", raw_score: 0.5, weight: 0.12, contribution: 0.06, detail: "24d" },
      { criterion: "effort_fit", raw_score: 1.0, weight: 0.18, contribution: 0.18, detail: "Fits" },
      { criterion: "value", raw_score: 0.8, weight: 0.05, contribution: 0.04, detail: "$15k" },
      { criterion: "type_preference", raw_score: 1.0, weight: 0.08, contribution: 0.08, detail: "Preferred" },
    ],
    explanation: "Score 0.880: driven by topic_fit and eligibility_match.",
  },
];

const mockStats: DashboardStats = {
  total_opportunities: 2,
  by_type: { fellowship: 1, grant: 1 },
  deadlines_this_month: 1,
  funnel: {
    total_opportunities: 2,
    total_tracked: 1,
    by_stage: { saved: 1, preparing: 0, applied: 0, interview: 0, accepted: 0, rejected: 0, withdrawn: 0 },
    conversion: { tracked_to_applied: 0, applied_to_interview: 0, interview_to_accepted: 0 },
  },
  value_by_topic: { climate: 15000, water: 5400 },
  reminders: { upcoming: [{ opportunity_id: 1, title: "Solar Microgrid Fellowship", due_at: "2026-07-01T00:00:00Z", days_left: 5 }], overdue: [] },
  data: "synthetic sample data",
};

function setupFetchMock(overrides: Partial<Record<string, () => Promise<Response>>> = {}) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    for (const [key, handler] of Object.entries(overrides)) {
      if (url.includes(key) && handler) return handler();
    }
    if (url.includes("/api/health")) {
      return new Response(JSON.stringify({ status: "ok", offline: true, has_sample_data: true, data: "synthetic sample data" }));
    }
    if (url.includes("/api/opportunities")) {
      return new Response(JSON.stringify({ items: mockOpps, total: 2, page: 1, page_size: 10, data: "synthetic sample data" }));
    }
    if (url.includes("/api/rank")) {
      return new Response(JSON.stringify({ profile: mockProfile, items: mockRanked, data: "synthetic sample data" }));
    }
    if (url.includes("/api/profile") && init?.method === "PUT") {
      return new Response(JSON.stringify({ profile: mockProfile }));
    }
    if (url.includes("/api/profile")) {
      return new Response(JSON.stringify({ profile: mockProfile }));
    }
    if (url.includes("/api/dashboard/stats")) {
      return new Response(JSON.stringify(mockStats));
    }
    if (url.includes("/api/pipeline/1/transition")) {
      return new Response(JSON.stringify({ opportunity: { ...mockOpps[0], pipeline_status: "preparing" } }));
    }
    if (url.includes("/api/import")) {
      return new Response(JSON.stringify({ format: "csv", imported: 1, duplicates_skipped: 0, quarantined: 1, errors: [{ row_number: 3, error: "Invalid type", raw_preview: "bad" }] }));
    }
    return new Response(JSON.stringify({}));
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("Sustainable Opportunity Tracker UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("1. renders loading state initially", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<App />);
    expect(screen.getByTestId("loading-state")).toBeInTheDocument();
  });

  it("2. displays persistent SAMPLE DATA badge when sample data is active", async () => {
    setupFetchMock();
    render(<App />);
    expect(await screen.findByTestId("sample-data-badge")).toHaveTextContent("SAMPLE DATA");
  });

  it("3. renders opportunities list and detail explanation", async () => {
    setupFetchMock();
    render(<App />);
    expect((await screen.findAllByText("Solar Microgrid Fellowship")).length).toBeGreaterThan(0);
    expect(screen.getByTestId("ranking-explanation")).toHaveTextContent("Score 0.880");
  });

  it("4. renders XSS payload as inert text without executing script", async () => {
    setupFetchMock();
    render(<App />);
    const xssNode = await screen.findByText("<script>alert('xss')</script> Grant");
    expect(xssNode).toBeInTheDocument();
    expect(document.querySelectorAll("script").length).toBe(0);
  });

  it("5. shows empty state when no opportunities match", async () => {
    setupFetchMock({
      "/api/opportunities": async () =>
        new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 10 })),
    });
    render(<App />);
    expect(await screen.findByTestId("empty-state")).toBeInTheDocument();
  });

  it("6. shows error alert when API fails", async () => {
    setupFetchMock({
      "/api/health": async () => new Response(JSON.stringify({ detail: "Backend unavailable" }), { status: 500 }),
    });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Backend unavailable");
  });

  it("7. filters by search input and triggers API query", async () => {
    const fetchMock = setupFetchMock();
    render(<App />);
    const search = await screen.findByLabelText("Search opportunities");
    fireEvent.change(search, { target: { value: "solar" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("q=solar"), undefined);
    });
  });

  it("8. filters by type dropdown", async () => {
    const fetchMock = setupFetchMock();
    render(<App />);
    const sel = await screen.findByLabelText("Filter by type");
    fireEvent.change(sel, { target: { value: "grant" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("type=grant"), undefined);
    });
  });

  it("9. filters by topic slug input", async () => {
    const fetchMock = setupFetchMock();
    render(<App />);
    const topic = await screen.findByLabelText("Filter by topic");
    fireEvent.change(topic, { target: { value: "climate" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("topic=climate"), undefined);
    });
  });

  it("10. changes sort order", async () => {
    const fetchMock = setupFetchMock();
    render(<App />);
    const sort = await screen.findByLabelText("Sort by");
    fireEvent.change(sort, { target: { value: "value" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("sort_by=value"), undefined);
    });
  });

  it("11. toggles dark mode class", async () => {
    setupFetchMock();
    const { container } = render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByLabelText("Toggle dark mode"));
    expect(container.firstChild).toHaveClass("dark");
  });

  it("12. updates profile weight slider and triggers PUT /api/profile + re-rank", async () => {
    const fetchMock = setupFetchMock();
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByText("Profile & Weights"));
    const slider = await screen.findByLabelText("Weight topic_fit");
    fireEvent.change(slider, { target: { value: "0.8" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/profile"),
        expect.objectContaining({ method: "PUT" })
      );
    });
  });

  it("13. switches to Pipeline view and executes transition", async () => {
    const fetchMock = setupFetchMock();
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByText("Pipeline"));
    const btn = await screen.findByText("-> preparing");
    fireEvent.click(btn);
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/pipeline/1/transition"),
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("14. displays pipeline error when backend rejects invalid transition (409)", async () => {
    setupFetchMock({
      "/api/pipeline/1/transition": async () =>
        new Response(JSON.stringify({ detail: "Transition not allowed" }), { status: 409 }),
    });
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByText("Pipeline"));
    fireEvent.click(await screen.findByText("-> preparing"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Transition not allowed");
  });

  it("15. renders Timeline view with .ics export link", async () => {
    setupFetchMock();
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByText("Timeline"));
    expect(await screen.findByText("Export .ics Calendar")).toHaveAttribute("href", "/api/deadlines.ics");
  });

  it("16. renders Dashboard view with KPI metrics", async () => {
    setupFetchMock();
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByText("Dashboard"));
    expect(await screen.findByText("Total Opportunities")).toBeInTheDocument();
    expect(screen.getByText("Deadlines This Month")).toBeInTheDocument();
  });

  it("17. uploads file on Import view and shows quarantine error report", async () => {
    setupFetchMock();
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByText("Import"));
    const input = await screen.findByLabelText("Upload opportunities file");
    const file = new File(["title\n"], "opps.csv", { type: "text/csv" });
    fireEvent.change(input, { target: { files: [file] } });
    expect(await screen.findByTestId("import-report")).toHaveTextContent("Row 3: Invalid type");
  });

  it("18. shows import error alert on 413 oversized payload", async () => {
    setupFetchMock({
      "/api/import": async () =>
        new Response(JSON.stringify({ detail: "Import file exceeds size limit" }), { status: 413 }),
    });
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    fireEvent.click(screen.getByText("Import"));
    const input = await screen.findByLabelText("Upload opportunities file");
    fireEvent.change(input, { target: { files: [new File(["x"], "big.csv")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Import file exceeds size limit");
  });

  it("19. selects second opportunity and shows Save to Pipeline button", async () => {
    setupFetchMock();
    render(<App />);
    const second = await screen.findByText("<script>alert('xss')</script> Grant");
    fireEvent.click(second);
    expect(await screen.findByText("Save to Pipeline")).toBeInTheDocument();
  });

  it("20. hides SAMPLE DATA badge when has_sample_data is false", async () => {
    setupFetchMock({
      "/api/health": async () =>
        new Response(JSON.stringify({ status: "ok", offline: true, has_sample_data: false })),
      "/api/opportunities": async () =>
        new Response(JSON.stringify({ items: [{ ...mockOpps[0], is_sample: false }], total: 1, page: 1, page_size: 10 })),
    });
    render(<App />);
    await screen.findAllByText("Solar Microgrid Fellowship");
    expect(screen.queryByTestId("sample-data-badge")).not.toBeInTheDocument();
  });
});
