"""FastAPI local-first backend for Sustainable Opportunity Tracker."""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from opptracker.io_formats import (
    MAX_IMPORT_BYTES,
    PayloadTooLargeError,
    export_csv,
    export_ics,
    export_json,
    import_opportunities,
)
from opptracker.models import (
    Clock,
    OpportunityCreate,
    OpportunityUpdate,
    PipelineTransitionRequest,
    SavedSearchCreate,
    SystemClock,
    UserProfileUpdate,
)
from opptracker.pipeline import compute_funnel_stats, compute_reminders
from opptracker.ranking import rank_opportunities
from opptracker.search import filter_and_search
from opptracker.storage import (
    DuplicateOpportunityError,
    InvalidTransitionError,
    NotFoundError,
    TrackerStorage,
)


def _with_sample_meta(storage: TrackerStorage, payload: dict[str, Any]) -> dict[str, Any]:
    if storage.has_sample_data():
        payload["data"] = "synthetic sample data"
    return payload


def create_app(
    db_path: str | Path | None = None,
    *,
    clock: Clock | None = None,
    cors_origin: str = "http://localhost:5173",
    max_import_bytes: int = MAX_IMPORT_BYTES,
) -> FastAPI:
    """Create the FastAPI application bound to a local SQLite database."""
    resolved_db = str(db_path or os.getenv("OPPTRACKER_DB_PATH", "opptracker.db"))
    clk = clock or SystemClock()
    storage = TrackerStorage(resolved_db, clock=clk)

    app = FastAPI(title="Sustainable Opportunity Tracker", version="0.1.0")
    app.state.storage = storage
    app.state.clock = clk

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[cors_origin],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(Exception)
    async def _safe_exception_handler(_req: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return _with_sample_meta(
            storage,
            {
                "status": "ok",
                "offline": True,
                "has_sample_data": storage.has_sample_data(),
            },
        )

    @app.get("/api/opportunities")
    def list_opportunities(
        opp_type: str | None = Query(default=None, alias="type"),
        topic: str | None = Query(default=None),
        region: str | None = Query(default=None),
        eligibility: str | None = Query(default=None),
        deadline_within_days: int | None = Query(default=None, ge=0),
        min_value_usd: float | None = Query(default=None, ge=0.0),
        max_value_usd: float | None = Query(default=None, ge=0.0),
        q: str | None = Query(default=None),
        sort_by: str = Query(default="deadline"),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=200),
    ) -> dict[str, Any]:
        all_opps = storage.list_opportunities()
        items, total = filter_and_search(
            all_opps,
            opp_type=opp_type,
            topic=topic,
            region=region,
            eligibility=eligibility,
            deadline_within_days=deadline_within_days,
            min_value_usd=min_value_usd,
            max_value_usd=max_value_usd,
            q=q,
            sort_by=sort_by,
            page=page,
            page_size=page_size,
            clock=clk,
        )
        return _with_sample_meta(
            storage,
            {
                "items": [o.model_dump(mode="json") for o in items],
                "total": total,
                "page": page,
                "page_size": page_size,
            },
        )

    @app.post("/api/opportunities", status_code=201)
    def create_opportunity(body: OpportunityCreate) -> dict[str, Any]:
        try:
            opp = storage.create_opportunity(body)
        except DuplicateOpportunityError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _with_sample_meta(storage, {"opportunity": opp.model_dump(mode="json")})

    @app.get("/api/opportunities/{opp_id}")
    def get_opportunity(opp_id: int) -> dict[str, Any]:
        try:
            opp = storage.get_opportunity(opp_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _with_sample_meta(storage, {"opportunity": opp.model_dump(mode="json")})

    @app.patch("/api/opportunities/{opp_id}")
    def update_opportunity(opp_id: int, body: OpportunityUpdate) -> dict[str, Any]:
        try:
            opp = storage.update_opportunity(opp_id, body)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except DuplicateOpportunityError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _with_sample_meta(storage, {"opportunity": opp.model_dump(mode="json")})

    @app.delete("/api/opportunities/{opp_id}")
    def delete_opportunity(opp_id: int) -> dict[str, Any]:
        try:
            storage.delete_opportunity(opp_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _with_sample_meta(storage, {"deleted": opp_id})

    @app.post("/api/import")
    async def import_file(
        file: UploadFile = File(...),
        fmt: str | None = Query(default=None),
    ) -> dict[str, Any]:
        raw = await file.read(max_import_bytes + 1)
        if len(raw) > max_import_bytes:
            raise HTTPException(status_code=413, detail="Import file exceeds size limit")
        inferred_fmt = fmt or Path(file.filename or "upload.csv").suffix.lstrip(".") or "csv"
        try:
            report = import_opportunities(storage, raw, inferred_fmt, max_bytes=max_import_bytes)
        except PayloadTooLargeError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _with_sample_meta(storage, report.model_dump(mode="json"))

    @app.get("/api/export")
    def export_file(fmt: str = Query(default="json")) -> Response:
        opps = storage.list_opportunities()
        f = fmt.strip().lower()
        if f == "csv":
            return Response(
                content=export_csv(opps),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="opportunities.csv"'},
            )
        if f == "ics":
            return Response(
                content=export_ics(opps, now=clk.now()),
                media_type="text/calendar; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="deadlines.ics"'},
            )
        if f == "json":
            return Response(
                content=export_json(opps),
                media_type="application/json; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="opportunities.json"'},
            )
        raise HTTPException(status_code=422, detail=f"Unsupported export format: {fmt}")

    @app.get("/api/rank")
    def rank_for_profile(
        profile_id: int = Query(default=1, ge=1),
        include_ineligible: bool = Query(default=False),
    ) -> dict[str, Any]:
        try:
            profile = storage.get_profile(profile_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        ranked = rank_opportunities(
            storage.list_opportunities(),
            profile,
            clock=clk,
            include_ineligible=include_ineligible,
        )
        return _with_sample_meta(
            storage,
            {
                "profile": profile.model_dump(mode="json"),
                "items": [r.model_dump(mode="json") for r in ranked],
            },
        )

    @app.get("/api/profile")
    def get_profile(profile_id: int = Query(default=1, ge=1)) -> dict[str, Any]:
        try:
            prof = storage.get_profile(profile_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _with_sample_meta(storage, {"profile": prof.model_dump(mode="json")})

    @app.put("/api/profile")
    def update_profile(body: UserProfileUpdate, profile_id: int = Query(default=1, ge=1)) -> dict[str, Any]:
        prof = storage.update_profile(body, profile_id=profile_id)
        return _with_sample_meta(storage, {"profile": prof.model_dump(mode="json")})

    @app.get("/api/pipeline")
    def get_pipeline() -> dict[str, Any]:
        opps = storage.list_opportunities()
        tracked = [o for o in opps if o.pipeline_status is not None]
        history = storage.get_pipeline_history()
        return _with_sample_meta(
            storage,
            {
                "items": [o.model_dump(mode="json") for o in tracked],
                "history": [h.model_dump(mode="json") for h in history],
                "funnel": compute_funnel_stats(opps),
            },
        )

    @app.post("/api/pipeline/{opp_id}/transition")
    def transition_pipeline(opp_id: int, body: PipelineTransitionRequest) -> dict[str, Any]:
        try:
            opp = storage.transition_pipeline(
                opp_id, body.to_status, notes=body.notes, follow_up_date=body.follow_up_date
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except InvalidTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _with_sample_meta(storage, {"opportunity": opp.model_dump(mode="json")})

    @app.get("/api/dashboard/stats")
    def dashboard_stats() -> dict[str, Any]:
        opps = storage.list_opportunities()
        now = clk.now()
        by_type = dict(Counter(o.type for o in opps))
        value_by_topic: dict[str, float] = defaultdict(float)
        deadlines_this_month = 0
        for o in opps:
            if o.deadline and not o.is_rolling:
                if o.deadline.year == now.year and o.deadline.month == now.month:
                    deadlines_this_month += 1
            for tag in o.topic_tags:
                value_by_topic[tag] += o.award_value_usd_equiv
        return _with_sample_meta(
            storage,
            {
                "total_opportunities": len(opps),
                "by_type": by_type,
                "deadlines_this_month": deadlines_this_month,
                "funnel": compute_funnel_stats(opps),
                "value_by_topic": {k: round(v, 2) for k, v in sorted(value_by_topic.items())},
                "reminders": compute_reminders(opps, clock=clk),
            },
        )

    @app.get("/api/deadlines.ics")
    def deadlines_ics() -> Response:
        opps = storage.list_opportunities()
        return Response(
            content=export_ics(opps, now=clk.now()),
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="deadlines.ics"'},
        )

    @app.get("/api/saved-searches")
    def list_saved_searches() -> dict[str, Any]:
        return _with_sample_meta(
            storage,
            {"items": [s.model_dump(mode="json") for s in storage.list_saved_searches()]},
        )

    @app.post("/api/saved-searches", status_code=201)
    def create_saved_search(body: SavedSearchCreate) -> dict[str, Any]:
        try:
            saved = storage.create_saved_search(body)
        except DuplicateOpportunityError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _with_sample_meta(storage, {"saved_search": saved.model_dump(mode="json")})

    return app
