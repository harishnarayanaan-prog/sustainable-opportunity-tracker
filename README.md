# Sustainable Opportunity Tracker (`opptracker`)

A **local-first, 100% offline** full-stack application for tracking sustainability-related opportunities (grants, fellowships, internships, competitions, events, scholarships) with transparent weighted-sum ranking, pipeline state tracking, deadline calendars, and local CSV/JSON/ICS import/export.

> **Privacy & Offline Guarantee**: Runs strictly on `127.0.0.1` with local SQLite storage and zero outbound network calls. All bundled sample opportunities are **synthetic** (fictional organisations and fictional programmes) and labelled `"synthetic sample data"`.

## Setup & Startup Commands (Windows PowerShell)

```powershell
# 1. Backend setup & seed synthetic sample data
cd D:\Projects\SustainableOpportunityTracker
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
.\.venv\Scripts\python.exe -m opptracker.cli seed-sample --db opptracker.db --count 24
.\.venv\Scripts\python.exe -m opptracker.cli serve --host 127.0.0.1 --port 8000 --db opptracker.db

# 2. Frontend setup & dev server (http://localhost:5173)
cd D:\Projects\SustainableOpportunityTracker\frontend
npm install
npm run dev
```

## API Reference

| Endpoint | Purpose | Status Codes |
|---|---|---|
| `GET /api/health` | Service health & sample-data flag | `200` |
| `GET /api/opportunities` | Filter, BM25 search, sort, paginate | `200`, `422` |
| `POST /api/opportunities` | Create opportunity | `201`, `409`, `422` |
| `GET/PATCH/DELETE /api/opportunities/{id}` | Read, update, or delete opportunity | `200`, `404`, `409`, `422` |
| `POST /api/import` | Upload CSV/JSON/ICS (size-limited) | `200`, `413`, `422` |
| `GET /api/export?fmt=csv\|json\|ics` | Formula-safe CSV / JSON / ICS export | `200`, `422` |
| `GET /api/rank?profile_id=1` | Explainable ranked list with criterion breakdown | `200`, `404` |
| `GET/PUT /api/profile` | Read or update student profile & weights | `200`, `404`, `422` |
| `GET /api/pipeline` | Pipeline items, history & conversion funnel | `200` |
| `POST /api/pipeline/{id}/transition` | Validated stage transition | `200`, `404`, `409`, `422` |
| `GET /api/dashboard/stats` | Counts, deadlines this month, reminders | `200` |
| `GET /api/deadlines.ics` | RFC 5545 calendar of concrete deadlines | `200` |

## Documentation & Limitations

- [docs/architecture.md](docs/architecture.md) — System Mermaid diagram & module boundaries
- [docs/ranking.md](docs/ranking.md) — Weighted-sum formula, curves, and illustrative FX rates
- [docs/ranking_evaluation.md](docs/ranking_evaluation.md) — Locked synthetic evaluation (`NDCG@10 = 0.9895` vs `0.2725` keyword baseline; *synthetic corpus; author-written relevance labels; small sample; not real user preference*)
- [docs/data_model.md](docs/data_model.md) — SQLite schema
- [docs/verification_matrix.md](docs/verification_matrix.md) — Verification matrix
- **Pending (COULD tier)**: Live source adapters, email reminders, multi-user authentication, Docker.
