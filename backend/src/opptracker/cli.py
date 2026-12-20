"""Typer CLI for Sustainable Opportunity Tracker (opptracker)."""

from __future__ import annotations

import json
from pathlib import Path

import typer
import uvicorn

from opptracker.io_formats import export_csv, export_ics, export_json, import_opportunities
from opptracker.ranking import rank_opportunities
from opptracker.sample_data import seed_sample_data
from opptracker.storage import TrackerStorage

app = typer.Typer(help="Local-first Sustainable Opportunity Tracker CLI (offline).")


@app.command("seed-sample")
def cmd_seed_sample(
    db: Path = typer.Option(Path("opptracker.db"), help="SQLite DB path"),
    count: int = typer.Option(24, help="Number of synthetic sample opportunities"),
) -> None:
    """Seed fictional synthetic sustainability opportunities into local SQLite."""
    storage = TrackerStorage(db)
    inserted = seed_sample_data(storage, count=count)
    typer.echo(json.dumps({"inserted": inserted, "data": "synthetic sample data"}))


@app.command("import")
def cmd_import(
    file: Path = typer.Argument(..., exists=True, help="CSV, JSON, or ICS file to import"),
    db: Path = typer.Option(Path("opptracker.db"), help="SQLite DB path"),
    fmt: str | None = typer.Option(None, help="Override format: csv|json|ics"),
) -> None:
    """Import opportunities from a local CSV, JSON, or ICS file."""
    storage = TrackerStorage(db)
    inferred = fmt or file.suffix.lstrip(".") or "csv"
    report = import_opportunities(storage, file.read_bytes(), inferred)
    typer.echo(report.model_dump_json(indent=2))


@app.command("rank")
def cmd_rank(
    profile: int = typer.Option(1, "--profile", help="Profile ID"),
    db: Path = typer.Option(Path("opptracker.db"), help="SQLite DB path"),
    limit: int = typer.Option(10, help="Top N results to display"),
) -> None:
    """Rank stored opportunities for a profile with explanations."""
    storage = TrackerStorage(db)
    prof = storage.get_profile(profile)
    ranked = rank_opportunities(storage.list_opportunities(), prof)[:limit]
    typer.echo(
        json.dumps(
            [
                {
                    "id": r.opportunity.id,
                    "title": r.opportunity.title,
                    "score": round(r.total_score, 4),
                    "explanation": r.explanation,
                }
                for r in ranked
            ],
            indent=2,
        )
    )


@app.command("export")
def cmd_export(
    out: Path = typer.Option(Path("opportunities.json"), help="Output file path"),
    fmt: str = typer.Option("json", help="Export format: csv|json|ics"),
    db: Path = typer.Option(Path("opptracker.db"), help="SQLite DB path"),
) -> None:
    """Export stored opportunities to CSV, JSON, or ICS."""
    storage = TrackerStorage(db)
    opps = storage.list_opportunities()
    f = fmt.strip().lower()
    if f == "csv":
        content = export_csv(opps)
    elif f == "ics":
        content = export_ics(opps)
    elif f == "json":
        content = export_json(opps)
    else:
        raise typer.BadParameter(f"Unsupported format: {fmt}")
    out.write_text(content, encoding="utf-8")
    typer.echo(json.dumps({"exported": len(opps), "format": f, "path": str(out)}))


@app.command("serve")
def cmd_serve(
    host: str = typer.Option("127.0.0.1", help="Bind host (local-first default 127.0.0.1)"),
    port: int = typer.Option(8000, help="Bind port"),
    db: Path = typer.Option(Path("opptracker.db"), help="SQLite DB path"),
) -> None:
    """Run the local FastAPI backend server."""
    from opptracker.api import create_app

    fastapi_app = create_app(db_path=db)
    uvicorn.run(fastapi_app, host=host, port=port)


if __name__ == "__main__":
    app()
