import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Calendar,
  FileUp,
  Filter,
  Kanban,
  LayoutDashboard,
  Moon,
  Sliders,
  Sun,
} from "lucide-react";
import { api } from "./api";
import type {
  DashboardStats,
  ImportReport,
  Opportunity,
  PipelineStatus,
  ProfileWeights,
  RankedOpportunity,
  UserProfile,
} from "./types";

type TabId = "opportunities" | "profile" | "pipeline" | "timeline" | "dashboard" | "import";

const PIPELINE_STAGES: PipelineStatus[] = [
  "saved",
  "preparing",
  "applied",
  "interview",
  "accepted",
  "rejected",
  "withdrawn",
];

const NEXT_STAGE: Record<PipelineStatus, PipelineStatus[]> = {
  saved: ["preparing", "applied", "withdrawn"],
  preparing: ["applied", "withdrawn"],
  applied: ["interview", "accepted", "rejected", "withdrawn"],
  interview: ["accepted", "rejected", "withdrawn"],
  accepted: ["withdrawn"],
  rejected: [],
  withdrawn: ["saved"],
};

export default function App() {
  const [tab, setTab] = useState<TabId>("opportunities");
  const [darkMode, setDarkMode] = useState(false);
  const [hasSampleData, setHasSampleData] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Opportunities + filters
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [totalOpps, setTotalOpps] = useState(0);
  const [page, setPage] = useState(1);
  const [searchQ, setSearchQ] = useState("");
  const [filterType, setFilterType] = useState("");
  const [filterTopic, setFilterTopic] = useState("");
  const [sortBy, setSortBy] = useState("deadline");

  // Ranking + detail
  const [ranked, setRanked] = useState<RankedOpportunity[]>([]);
  const [selectedOppId, setSelectedOppId] = useState<number | null>(null);

  // Profile
  const [profile, setProfile] = useState<UserProfile | null>(null);

  // Dashboard
  const [stats, setStats] = useState<DashboardStats | null>(null);

  // Pipeline
  const [pipelineError, setPipelineError] = useState<string | null>(null);

  // Import
  const [importReport, setImportReport] = useState<ImportReport | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: "10",
        sort_by: sortBy,
      });
      if (searchQ.trim()) params.set("q", searchQ.trim());
      if (filterType) params.set("type", filterType);
      if (filterTopic.trim()) params.set("topic", filterTopic.trim());

      const [healthRes, oppRes, rankRes, profRes, statsRes] = await Promise.all([
        api.health(),
        api.listOpportunities(params),
        api.rank(),
        api.getProfile(),
        api.dashboardStats(),
      ]);
      setHasSampleData(Boolean(healthRes.has_sample_data || oppRes.data === "synthetic sample data"));
      setOpportunities(oppRes.items);
      setTotalOpps(oppRes.total);
      setRanked(rankRes.items);
      setProfile(profRes.profile);
      setStats(statsRes);
      if (oppRes.items.length > 0) {
        setSelectedOppId((prev) => prev ?? oppRes.items[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load tracker data");
    } finally {
      setLoading(false);
    }
  }, [page, sortBy, searchQ, filterType, filterTopic]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const selectedRanked =
    ranked.find((r) => r.opportunity.id === selectedOppId) || null;
  const selectedOpp =
    opportunities.find((o) => o.id === selectedOppId) ||
    selectedRanked?.opportunity ||
    null;

  async function handleWeightChange(key: keyof ProfileWeights, value: number) {
    if (!profile) return;
    const updated: UserProfile = {
      ...profile,
      weights: { ...profile.weights, [key]: value },
    };
    setProfile(updated);
    try {
      await api.updateProfile(updated);
      const rankRes = await api.rank();
      setRanked(rankRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update weights");
    }
  }

  async function handleTransition(oppId: number, toStatus: PipelineStatus) {
    setPipelineError(null);
    try {
      await api.transitionPipeline(oppId, toStatus);
      await loadAll();
    } catch (err) {
      setPipelineError(err instanceof Error ? err.message : "Transition failed");
    }
  }

  async function handleImportUpload(file: File | null) {
    if (!file) return;
    setImportError(null);
    try {
      const report = await api.importFile(file);
      setImportReport(report);
      await loadAll();
    } catch (err) {
      setImportError(err instanceof Error ? err.message : "Import failed");
    }
  }

  return (
    <div className={darkMode ? "dark min-h-screen bg-slate-950 text-slate-100" : "min-h-screen bg-slate-50 text-slate-900"}>
      <header className="border-b bg-white dark:bg-slate-900 dark:border-slate-800 px-6 py-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-bold tracking-tight">Sustainable Opportunity Tracker</h1>
          {hasSampleData && (
            <span
              data-testid="sample-data-badge"
              className="rounded-full bg-amber-100 text-amber-900 px-3 py-0.5 text-xs font-semibold border border-amber-300"
            >
              SAMPLE DATA (Synthetic)
            </span>
          )}
          <span className="rounded bg-emerald-100 text-emerald-900 px-2 py-0.5 text-xs font-medium">
            Local-First Offline
          </span>
        </div>

        <button
          type="button"
          aria-label="Toggle dark mode"
          onClick={() => setDarkMode((d) => !d)}
          className="inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm dark:border-slate-700"
        >
          {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          {darkMode ? "Light" : "Dark"}
        </button>
      </header>

      <nav aria-label="Primary views" className="border-b bg-white dark:bg-slate-900 dark:border-slate-800 px-6 flex gap-2 overflow-x-auto">
        {(
          [
            ["opportunities", "Opportunities", Filter],
            ["profile", "Profile & Weights", Sliders],
            ["pipeline", "Pipeline", Kanban],
            ["timeline", "Timeline", Calendar],
            ["dashboard", "Dashboard", LayoutDashboard],
            ["import", "Import", FileUp],
          ] as const
        ).map(([id, label, Icon]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`inline-flex items-center gap-1.5 px-3 py-2.5 text-sm font-medium border-b-2 ${
              tab === id
                ? "border-emerald-600 text-emerald-700 dark:text-emerald-400"
                : "border-transparent text-slate-600 dark:text-slate-400"
            }`}
          >
            <Icon className="w-4 h-4" />
            {label}
          </button>
        ))}
      </nav>

      <main className="max-w-7xl mx-auto p-6 space-y-6">
        {error && (
          <div role="alert" className="rounded border border-red-300 bg-red-50 text-red-900 px-4 py-3 text-sm">
            {error}
          </div>
        )}

        {loading && (
          <div data-testid="loading-state" className="text-sm text-slate-500">
            Loading local opportunities...
          </div>
        )}

        {!loading && tab === "opportunities" && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <section className="lg:col-span-2 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 bg-white dark:bg-slate-900 p-3 rounded border dark:border-slate-800">
                <input
                  aria-label="Search opportunities"
                  placeholder="Search keywords..."
                  value={searchQ}
                  onChange={(e) => {
                    setPage(1);
                    setSearchQ(e.target.value);
                  }}
                  className="border rounded px-2.5 py-1.5 text-sm dark:bg-slate-800 dark:border-slate-700"
                />
                <select
                  aria-label="Filter by type"
                  value={filterType}
                  onChange={(e) => {
                    setPage(1);
                    setFilterType(e.target.value);
                  }}
                  className="border rounded px-2.5 py-1.5 text-sm dark:bg-slate-800 dark:border-slate-700"
                >
                  <option value="">All types</option>
                  <option value="grant">Grant</option>
                  <option value="fellowship">Fellowship</option>
                  <option value="internship">Internship</option>
                  <option value="competition">Competition</option>
                  <option value="event">Event</option>
                  <option value="scholarship">Scholarship</option>
                </select>
                <input
                  aria-label="Filter by topic"
                  placeholder="Topic slug (e.g. climate)"
                  value={filterTopic}
                  onChange={(e) => {
                    setPage(1);
                    setFilterTopic(e.target.value);
                  }}
                  className="border rounded px-2.5 py-1.5 text-sm dark:bg-slate-800 dark:border-slate-700"
                />
                <select
                  aria-label="Sort by"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value)}
                  className="border rounded px-2.5 py-1.5 text-sm dark:bg-slate-800 dark:border-slate-700"
                >
                  <option value="deadline">Deadline</option>
                  <option value="value">Award Value</option>
                  <option value="title">Title</option>
                  <option value="relevance">Relevance (BM25)</option>
                </select>
              </div>

              {opportunities.length === 0 ? (
                <div data-testid="empty-state" className="rounded border bg-white dark:bg-slate-900 p-8 text-center text-sm text-slate-500">
                  No opportunities match the current filters.
                </div>
              ) : (
                <ul className="space-y-2">
                  {opportunities.map((opp) => {
                    const rankItem = ranked.find((r) => r.opportunity.id === opp.id);
                    return (
                      <li key={opp.id}>
                        <button
                          type="button"
                          onClick={() => setSelectedOppId(opp.id)}
                          className={`w-full text-left rounded border p-3.5 bg-white dark:bg-slate-900 dark:border-slate-800 hover:border-emerald-500 ${
                            selectedOppId === opp.id ? "ring-2 ring-emerald-500" : ""
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-sm">{opp.title}</span>
                            <span className="text-xs rounded bg-slate-100 dark:bg-slate-800 px-2 py-0.5">
                              {rankItem ? `Score ${rankItem.total_score.toFixed(3)}` : opp.type}
                            </span>
                          </div>
                          <div className="text-xs text-slate-500 mt-1">
                            {opp.organisation} · {opp.type} · {opp.region} ·{" "}
                            {opp.is_rolling ? "Rolling" : opp.deadline?.slice(0, 10) ?? "No deadline"}
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}

              <div className="flex items-center justify-between text-xs text-slate-600">
                <span>Showing {opportunities.length} of {totalOpps}</span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="border rounded px-2.5 py-1 disabled:opacity-40"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={page * 10 >= totalOpps}
                    onClick={() => setPage((p) => p + 1)}
                    className="border rounded px-2.5 py-1 disabled:opacity-40"
                  >
                    Next
                  </button>
                </div>
              </div>
            </section>

            <aside className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-4 space-y-4">
              {!selectedOpp ? (
                <p className="text-sm text-slate-500">Select an opportunity to inspect its ranking breakdown.</p>
              ) : (
                <>
                  <div>
                    <h2 className="font-bold text-base">{selectedOpp.title}</h2>
                    <p className="text-xs text-slate-500">{selectedOpp.organisation}</p>
                  </div>
                  <p className="text-sm">{selectedOpp.description}</p>
                  {selectedRanked && (
                    <div className="space-y-2">
                      <p data-testid="ranking-explanation" className="text-xs bg-emerald-50 dark:bg-emerald-950 text-emerald-900 dark:text-emerald-200 p-2 rounded">
                        {selectedRanked.explanation}
                      </p>
                      <div className="h-48 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={selectedRanked.criteria}>
                            <CartesianGrid strokeDasharray="3 3" />
                            <XAxis dataKey="criterion" tick={{ fontSize: 10 }} />
                            <YAxis domain={[0, 0.5]} tick={{ fontSize: 10 }} />
                            <Tooltip />
                            <Bar dataKey="contribution" fill="#059669" />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {!selectedOpp.pipeline_status && (
                      <button
                        type="button"
                        onClick={() => void handleTransition(selectedOpp.id, "saved")}
                        className="rounded bg-emerald-600 text-white px-3 py-1.5 text-xs font-medium"
                      >
                        Save to Pipeline
                      </button>
                    )}
                  </div>
                </>
              )}
            </aside>
          </div>
        )}

        {!loading && tab === "profile" && profile && (
          <section className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-6 space-y-4">
            <h2 className="text-lg font-semibold">Profile Ranking Weights ({profile.name})</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {(Object.keys(profile.weights) as Array<keyof ProfileWeights>).map((key) => (
                <label key={key} className="block space-y-1 text-sm">
                  <div className="flex justify-between">
                    <span className="font-medium">{key}</span>
                    <span>{profile.weights[key].toFixed(2)}</span>
                  </div>
                  <input
                    type="range"
                    aria-label={`Weight ${key}`}
                    min={0}
                    max={1}
                    step={0.05}
                    value={profile.weights[key]}
                    onChange={(e) => void handleWeightChange(key, Number(e.target.value))}
                    className="w-full"
                  />
                </label>
              ))}
            </div>
            <p className="text-xs text-slate-500">Top ranked right now: {ranked[0]?.opportunity.title ?? "None"}</p>
          </section>
        )}

        {!loading && tab === "pipeline" && (
          <section className="space-y-4">
            {pipelineError && (
              <div role="alert" className="rounded border border-red-300 bg-red-50 text-red-900 px-4 py-2 text-sm">
                {pipelineError}
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-4 lg:grid-cols-7 gap-3">
              {PIPELINE_STAGES.map((stage) => {
                const items = opportunities.filter((o) => o.pipeline_status === stage);
                return (
                  <div key={stage} className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-3 space-y-2">
                    <h3 className="text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-slate-400">
                      {stage} ({items.length})
                    </h3>
                    {items.map((opp) => (
                      <div key={opp.id} className="rounded border p-2 text-xs space-y-1.5 dark:border-slate-700">
                        <div className="font-medium">{opp.title}</div>
                        <div className="flex flex-wrap gap-1">
                          {NEXT_STAGE[stage].map((nxt) => (
                            <button
                              key={nxt}
                              type="button"
                              onClick={() => void handleTransition(opp.id, nxt)}
                              className="rounded bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 text-[11px]"
                            >
                              -&gt; {nxt}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {!loading && tab === "timeline" && (
          <section className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Deadline Timeline</h2>
              <a
                href="/api/deadlines.ics"
                className="rounded bg-emerald-600 text-white px-3 py-1.5 text-xs font-medium"
              >
                Export .ics Calendar
              </a>
            </div>
            <ul className="space-y-2">
              {opportunities.map((o) => (
                <li key={o.id} className="flex justify-between border-b pb-2 text-sm dark:border-slate-800">
                  <span>{o.title}</span>
                  <span className="text-slate-500">
                    {o.is_rolling ? "Rolling" : o.deadline?.slice(0, 10) ?? "TBD"}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {!loading && tab === "dashboard" && stats && (
          <section className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <div className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-4">
                <div className="text-xs text-slate-500">Total Opportunities</div>
                <div className="text-2xl font-bold">{stats.total_opportunities}</div>
              </div>
              <div className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-4">
                <div className="text-xs text-slate-500">Deadlines This Month</div>
                <div className="text-2xl font-bold">{stats.deadlines_this_month}</div>
              </div>
              <div className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-4">
                <div className="text-xs text-slate-500">Tracked in Pipeline</div>
                <div className="text-2xl font-bold">{stats.funnel.total_tracked}</div>
              </div>
              <div className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-4">
                <div className="text-xs text-slate-500">Upcoming Reminders</div>
                <div className="text-2xl font-bold">{stats.reminders.upcoming.length}</div>
              </div>
            </div>
            <div className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-4 h-64">
              <h3 className="text-sm font-semibold mb-2">Opportunities by Type</h3>
              <ResponsiveContainer width="100%" height="85%">
                <BarChart
                  data={Object.entries(stats.by_type).map(([name, count]) => ({ name, count }))}
                >
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#0284c7" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>
        )}

        {!loading && tab === "import" && (
          <section className="rounded border bg-white dark:bg-slate-900 dark:border-slate-800 p-6 space-y-4">
            <h2 className="text-lg font-semibold">Import Local CSV / JSON / ICS</h2>
            <input
              type="file"
              aria-label="Upload opportunities file"
              accept=".csv,.json,.ics"
              onChange={(e) => void handleImportUpload(e.target.files?.[0] ?? null)}
            />
            {importError && (
              <div role="alert" className="rounded border border-red-300 bg-red-50 text-red-900 p-3 text-sm">
                {importError}
              </div>
            )}
            {importReport && (
              <div data-testid="import-report" className="space-y-2 text-sm">
                <p>
                  Imported: <strong>{importReport.imported}</strong> · Duplicates skipped:{" "}
                  <strong>{importReport.duplicates_skipped}</strong> · Quarantined:{" "}
                  <strong>{importReport.quarantined}</strong>
                </p>
                {importReport.errors.length > 0 && (
                  <ul className="border rounded p-3 space-y-1 text-xs text-red-700">
                    {importReport.errors.map((err) => (
                      <li key={err.row_number}>
                        Row {err.row_number}: {err.error}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
