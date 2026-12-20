# Verification Matrix

| Feature / Area | Verification Evidence | Status |
|---|---|---|
| Normalization (dates, FX, URLs, tags) | `backend/tests/test_normalize_and_io.py` (including Hypothesis) | Unit-test verified |
| CSV/JSON/ICS Import/Export & Formula Neutralization | `backend/tests/test_normalize_and_io.py` | Integration-test verified |
| Filters, Pagination & BM25 Search | `backend/tests/test_search_rank_pipeline.py` | Unit-test verified |
| Explainable Ranking & Invariants | `backend/tests/test_search_rank_pipeline.py` | Unit-test verified |
| Pipeline Transitions, Funnel & Clock Reminders | `backend/tests/test_search_rank_pipeline.py` | Integration-test verified |
| FastAPI REST API, CORS, 413/409/404, Offline Socket Block | `backend/tests/test_api_cli_eval_security.py` | Integration-test verified |
| Typer CLI (`seed-sample`, `import`, `rank`, `export`) | `backend/tests/test_api_cli_eval_security.py` | Integration-test verified |
| React + TypeScript Frontend (20 Vitest tests + build) | `frontend/src/App.test.tsx`, `npm run build` | Build verified |
| Static Linting (`ruff`, `tsc --noEmit`) | `ruff check backend`, `npm run lint` | Lint verified |
| Live Scraping / Email Reminders / Auth / Docker | Not implemented (COULD tier) | Not verified |
