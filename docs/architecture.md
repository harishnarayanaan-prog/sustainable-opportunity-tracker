# Architecture (`opptracker`)

`SustainableOpportunityTracker` is a **local-first, 100% offline** full-stack application (`127.0.0.1`, SQLite storage, zero outbound network calls).

```mermaid
flowchart LR
    UI["React + Vite Frontend (localhost:5173)"] -->|HTTP JSON / File Upload| API["FastAPI Backend (127.0.0.1:8000)"]
    CLI["Typer CLI (opptracker)"] --> Storage["TrackerStorage (SQLite)"]
    API --> Storage
    API --> IO["io_formats (CSV / JSON / ICS)"]
    API --> Search["search (Filters + BM25)"]
    API --> Rank["ranking (Explainable Weighted Sum)"]
    API --> Pipe["pipeline (Transitions + Funnel + Reminders)"]
    IO --> Norm["normalize (Dates, FX, URLs, Tags)"]
    Storage --> Norm
```

## Module Responsibilities

- `opptracker.models`: Pydantic v2 schemas, `ALLOWED_TRANSITIONS`, `Clock` (`SystemClock`, `FixedClock`).
- `opptracker.normalize`: Timezone-aware deadline parsing, illustrative FX conversion, URL canonicalization, tag normalization, deduplication keys.
- `opptracker.storage`: Thread-safe SQLite CRUD, profile persistence, pipeline history, saved searches.
- `opptracker.io_formats`: Size-limited CSV/JSON/ICS import with quarantine error reporting, formula-injection-safe CSV export, RFC 5545 `.ics` export.
- `opptracker.search`: Multi-facet filtering, self-contained BM25 text search, sorting, pagination.
- `opptracker.ranking`: Hard eligibility/expiry filtering + weighted-sum `[0, 1]` scoring with exact additive contributions.
- `opptracker.pipeline`: Conversion funnel statistics and clock-driven upcoming/overdue reminders.
- `opptracker.api` & `opptracker.cli`: FastAPI REST endpoints and Typer CLI.
