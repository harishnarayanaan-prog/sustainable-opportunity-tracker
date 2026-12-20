"""API, CLI, security/privacy (offline socket block), concurrency, and evaluation tests."""

from __future__ import annotations

import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from opptracker.api import create_app
from opptracker.cli import app as cli_app
from opptracker.eval import generate_synthetic_eval_data, kendall_tau, ndcg_at_k, precision_at_k
from opptracker.io_formats import parse_ics_events
from opptracker.models import FixedClock
from opptracker.sample_data import seed_sample_data


def test_api_crud_import_export_rank_pipeline_and_cors(tmp_path: Path) -> None:
    clock = FixedClock(datetime(2026, 6, 1, tzinfo=timezone.utc))
    app = create_app(db_path=tmp_path / "api.db", clock=clock, max_import_bytes=512)
    seed_sample_data(app.state.storage, count=4, seed=2026)

    with TestClient(app) as client:
        # Health + synthetic sample metadata
        h = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
        assert h.status_code == 200
        assert h.json()["data"] == "synthetic sample data"
        assert h.headers.get("access-control-allow-origin") == "http://localhost:5173"

        # Disallowed origin gets no CORS header
        bad_cors = client.get("/api/health", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in bad_cors.headers

        # Create + SQLi-like payload stored as inert text
        sqli_title = "Climate'; DROP TABLE opportunities;--"
        c = client.post(
            "/api/opportunities",
            json={
                "title": sqli_title,
                "organisation": "Safe Org",
                "type": "grant",
                "topic_tags": ["climate"],
                "eligibility_tags": ["undergraduate"],
                "deadline": (clock.now() + timedelta(days=10)).isoformat(),
                "url": "https://example.invalid/sqli",
            },
        )
        assert c.status_code == 201
        opp_id = c.json()["opportunity"]["id"]
        assert c.json()["opportunity"]["title"] == sqli_title

        # Duplicate -> 409
        dup = client.post(
            "/api/opportunities",
            json={
                "title": sqli_title,
                "organisation": "Safe Org",
                "type": "grant",
                "url": "https://example.invalid/sqli",
            },
        )
        assert dup.status_code == 409

        # 404 unknown
        assert client.get("/api/opportunities/99999").status_code == 404

        # Patch & rank
        p = client.patch(f"/api/opportunities/{opp_id}", json={"award_value": 12000})
        assert p.status_code == 200
        r = client.get("/api/rank?profile_id=1")
        assert r.status_code == 200
        assert len(r.json()["items"]) >= 1

        # Pipeline transitions (valid + 409 invalid)
        assert client.post(f"/api/pipeline/{opp_id}/transition", json={"to_status": "applied"}).status_code == 409
        assert client.post(f"/api/pipeline/{opp_id}/transition", json={"to_status": "saved"}).status_code == 200
        assert client.get("/api/pipeline").status_code == 200

        # Dashboard & ICS
        dash = client.get("/api/dashboard/stats")
        assert dash.status_code == 200
        ics = client.get("/api/deadlines.ics")
        assert ics.status_code == 200
        assert len(parse_ics_events(ics.text)) >= 1

        # Oversized import -> 413
        big_resp = client.post(
            "/api/import",
            files={"file": ("big.csv", b"a" * 600, "text/csv")},
        )
        assert big_resp.status_code == 413

        # Saved search
        ss = client.post("/api/saved-searches", json={"name": "Climate Grants", "query_params": {"topic": "climate"}})
        assert ss.status_code == 201
        assert len(client.get("/api/saved-searches").json()["items"]) == 1

        # Delete
        assert client.delete(f"/api/opportunities/{opp_id}").status_code == 200


def test_concurrent_creates_and_no_outbound_network(tmp_path: Path, monkeypatch) -> None:
    def _block_socket(*_args, **_kwargs):
        raise RuntimeError("Outbound network is strictly forbidden in opptracker")

    monkeypatch.setattr(socket, "create_connection", _block_socket)

    app = create_app(db_path=tmp_path / "concurrent.db")
    with TestClient(app) as client:
        def _post(idx: int) -> int:
            resp = client.post(
                "/api/opportunities",
                json={
                    "title": f"Concurrent Opp {idx}",
                    "organisation": "Concurrent Org",
                    "type": "grant",
                    "url": f"https://example.invalid/c/{idx}",
                },
            )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(_post, range(12)))
        assert all(c == 201 for c in codes)
        assert client.get("/api/opportunities").json()["total"] == 12


def test_cli_commands(tmp_path: Path) -> None:
    runner = CliRunner()
    db_file = tmp_path / "cli.db"
    res_seed = runner.invoke(cli_app, ["seed-sample", "--db", str(db_file), "--count", "6"])
    assert res_seed.exit_code == 0

    res_rank = runner.invoke(cli_app, ["rank", "--db", str(db_file), "--limit", "3"])
    assert res_rank.exit_code == 0

    out_csv = tmp_path / "out.csv"
    res_exp = runner.invoke(cli_app, ["export", "--db", str(db_file), "--fmt", "csv", "--out", str(out_csv)])
    assert res_exp.exit_code == 0
    assert out_csv.exists()

    res_imp = runner.invoke(cli_app, ["import", str(out_csv), "--db", str(tmp_path / "cli2.db")])
    assert res_imp.exit_code == 0


def test_eval_metric_math_and_dataset_generation() -> None:
    assert ndcg_at_k([3, 2, 1, 0], 4) == 1.0
    assert precision_at_k([3, 0, 2, 1, 0], 5, min_rel=2) == 0.4
    assert kendall_tau([1, 2, 3], [1, 2, 3]) == 1.0
    assert kendall_tau([1, 2, 3], [3, 2, 1]) == -1.0

    opps, profs, labels, sha = generate_synthetic_eval_data(seed=2026)
    assert len(opps) == 420
    assert len(profs) == 20
    assert all(len(v) == 40 for v in labels.values())
    assert len(sha) == 64
