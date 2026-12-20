"""Thread-safe SQLite storage layer for Sustainable Opportunity Tracker."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from opptracker.models import (
    ALLOWED_TRANSITIONS,
    Clock,
    Opportunity,
    OpportunityCreate,
    OpportunityUpdate,
    PipelineHistoryEntry,
    PipelineStatus,
    ProfileWeights,
    SavedSearch,
    SavedSearchCreate,
    SystemClock,
    UserProfile,
    UserProfileUpdate,
)
from opptracker.normalize import (
    canonicalize_url,
    dedup_key,
    normalize_currency,
    normalize_region,
    normalize_tags,
    parse_deadline,
    to_usd_equivalent,
)


class DuplicateOpportunityError(Exception):
    """Raised when inserting a duplicate opportunity by canonical URL or title+organisation."""


class InvalidTransitionError(Exception):
    """Raised when a pipeline state transition is not permitted."""


class NotFoundError(Exception):
    """Raised when a requested entity does not exist."""


class TrackerStorage:
    """Thread-safe SQLite persistence for opportunities, profiles, pipeline, and saved searches."""

    def __init__(self, db_path: str | Path, clock: Clock | None = None) -> None:
        self.db_path = str(db_path)
        self.clock: Clock = clock or SystemClock()
        self._lock = threading.Lock()
        self._mem_conn: sqlite3.Connection | None = (
            sqlite3.connect(":memory:", check_same_thread=False)
            if self.db_path == ":memory:"
            else None
        )
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = self._mem_conn or sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if self._mem_conn is None:
                conn.close()

    def _init_schema(self) -> None:
        with self._lock, self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS opportunities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    organisation TEXT NOT NULL,
                    type TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    topic_tags TEXT NOT NULL DEFAULT '[]',
                    region TEXT NOT NULL DEFAULT 'global',
                    eligibility_tags TEXT NOT NULL DEFAULT '[]',
                    award_value REAL NOT NULL DEFAULT 0.0,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    award_value_usd_equiv REAL NOT NULL DEFAULT 0.0,
                    effort_hours_estimate REAL NOT NULL DEFAULT 10.0,
                    deadline TEXT,
                    is_rolling INTEGER NOT NULL DEFAULT 0,
                    posted_date TEXT,
                    url TEXT NOT NULL DEFAULT '',
                    canonical_url TEXT NOT NULL DEFAULT '',
                    dedup_key TEXT NOT NULL UNIQUE,
                    source TEXT NOT NULL DEFAULT 'manual',
                    is_sample INTEGER NOT NULL DEFAULT 0,
                    pipeline_status TEXT,
                    pipeline_notes TEXT NOT NULL DEFAULT '',
                    follow_up_date TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    name TEXT NOT NULL,
                    interest_tags TEXT NOT NULL,
                    career_stage TEXT NOT NULL,
                    region TEXT NOT NULL,
                    weekly_available_hours REAL NOT NULL,
                    preferred_types TEXT NOT NULL,
                    weights TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pipeline_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    opportunity_id INTEGER NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
                    from_status TEXT,
                    to_status TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    changed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS saved_searches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    query_params TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            existing_profile = conn.execute("SELECT id FROM profiles WHERE id = 1").fetchone()
            if existing_profile is None:
                default_prof = UserProfile(updated_at=self.clock.now())
                conn.execute(
                    """
                    INSERT INTO profiles (
                        id, name, interest_tags, career_stage, region,
                        weekly_available_hours, preferred_types, weights, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        1,
                        default_prof.name,
                        json.dumps(default_prof.interest_tags),
                        default_prof.career_stage,
                        default_prof.region,
                        default_prof.weekly_available_hours,
                        json.dumps(default_prof.preferred_types),
                        json.dumps(default_prof.weights.model_dump()),
                        default_prof.updated_at.isoformat(),
                    ),
                )

    @staticmethod
    def _parse_iso(val: str | None) -> datetime | None:
        if not val:
            return None
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    def _row_to_opp(self, row: sqlite3.Row) -> Opportunity:
        return Opportunity(
            id=int(row["id"]),
            title=row["title"],
            organisation=row["organisation"],
            type=row["type"],
            description=row["description"],
            topic_tags=json.loads(row["topic_tags"]),
            region=row["region"],
            eligibility_tags=json.loads(row["eligibility_tags"]),
            award_value=float(row["award_value"]),
            currency=row["currency"],
            award_value_usd_equiv=float(row["award_value_usd_equiv"]),
            effort_hours_estimate=float(row["effort_hours_estimate"]),
            deadline=self._parse_iso(row["deadline"]),
            is_rolling=bool(row["is_rolling"]),
            posted_date=self._parse_iso(row["posted_date"]),
            url=row["url"],
            canonical_url=row["canonical_url"],
            source=row["source"],
            is_sample=bool(row["is_sample"]),
            pipeline_status=row["pipeline_status"],
            pipeline_notes=row["pipeline_notes"],
            follow_up_date=self._parse_iso(row["follow_up_date"]),
            created_at=self._parse_iso(row["created_at"]) or self.clock.now(),
            updated_at=self._parse_iso(row["updated_at"]) or self.clock.now(),
        )

    def has_sample_data(self) -> bool:
        with self._lock, self.connect() as conn:
            row = conn.execute("SELECT 1 FROM opportunities WHERE is_sample = 1 LIMIT 1").fetchone()
            return row is not None

    def create_opportunity(self, data: OpportunityCreate) -> Opportunity:
        now_iso = self.clock.now().isoformat()
        canon_url = canonicalize_url(data.url)
        d_key = dedup_key(data.title, data.organisation, canon_url)
        dl_dt, is_rolling_parsed = parse_deadline(data.deadline)
        is_rolling = bool(data.is_rolling or is_rolling_parsed)
        if is_rolling:
            dl_dt = None
        posted_dt, _ = parse_deadline(data.posted_date)
        currency = normalize_currency(data.currency)
        usd_equiv = to_usd_equivalent(data.award_value, currency)
        topic_tags = normalize_tags(data.topic_tags)
        elig_tags = normalize_tags(data.eligibility_tags)
        region = normalize_region(data.region)

        with self._lock, self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM opportunities WHERE dedup_key = ?", (d_key,)
            ).fetchone()
            if existing is not None:
                raise DuplicateOpportunityError(f"Duplicate opportunity: {d_key}")
            cur = conn.execute(
                """
                INSERT INTO opportunities (
                    title, organisation, type, description, topic_tags, region, eligibility_tags,
                    award_value, currency, award_value_usd_equiv, effort_hours_estimate,
                    deadline, is_rolling, posted_date, url, canonical_url, dedup_key,
                    source, is_sample, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.title.strip(),
                    data.organisation.strip(),
                    data.type,
                    data.description.strip(),
                    json.dumps(topic_tags),
                    region,
                    json.dumps(elig_tags),
                    float(data.award_value),
                    currency,
                    usd_equiv,
                    float(data.effort_hours_estimate),
                    dl_dt.isoformat() if dl_dt else None,
                    1 if is_rolling else 0,
                    posted_dt.isoformat() if posted_dt else None,
                    data.url.strip(),
                    canon_url,
                    d_key,
                    data.source.strip(),
                    1 if data.is_sample else 0,
                    now_iso,
                    now_iso,
                ),
            )
            row = conn.execute(
                "SELECT * FROM opportunities WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return self._row_to_opp(row)

    def get_opportunity(self, opp_id: int) -> Opportunity:
        with self._lock, self.connect() as conn:
            row = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Opportunity {opp_id} not found")
            return self._row_to_opp(row)

    def list_opportunities(self) -> list[Opportunity]:
        with self._lock, self.connect() as conn:
            rows = conn.execute("SELECT * FROM opportunities ORDER BY id ASC").fetchall()
            return [self._row_to_opp(r) for r in rows]

    def update_opportunity(self, opp_id: int, patch: OpportunityUpdate) -> Opportunity:
        with self._lock, self.connect() as conn:
            row = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Opportunity {opp_id} not found")
            current = self._row_to_opp(row)

            title = patch.title.strip() if patch.title is not None else current.title
            org = patch.organisation.strip() if patch.organisation is not None else current.organisation
            opp_type = patch.type if patch.type is not None else current.type
            desc = patch.description.strip() if patch.description is not None else current.description
            topics = normalize_tags(patch.topic_tags) if patch.topic_tags is not None else current.topic_tags
            region = normalize_region(patch.region) if patch.region is not None else current.region
            elig = (
                normalize_tags(patch.eligibility_tags)
                if patch.eligibility_tags is not None
                else current.eligibility_tags
            )
            val = float(patch.award_value) if patch.award_value is not None else current.award_value
            curr = normalize_currency(patch.currency) if patch.currency is not None else current.currency
            usd_eq = to_usd_equivalent(val, curr)
            effort = (
                float(patch.effort_hours_estimate)
                if patch.effort_hours_estimate is not None
                else current.effort_hours_estimate
            )

            if patch.deadline is not None:
                dl_dt, parsed_roll = parse_deadline(patch.deadline)
            else:
                dl_dt, parsed_roll = current.deadline, False
            is_rolling = bool(patch.is_rolling if patch.is_rolling is not None else (current.is_rolling or parsed_roll))
            if is_rolling:
                dl_dt = None

            raw_url = patch.url.strip() if patch.url is not None else current.url
            canon_url = canonicalize_url(raw_url)
            d_key = dedup_key(title, org, canon_url)

            dup = conn.execute(
                "SELECT id FROM opportunities WHERE dedup_key = ? AND id != ?", (d_key, opp_id)
            ).fetchone()
            if dup is not None:
                raise DuplicateOpportunityError(f"Duplicate opportunity: {d_key}")

            now_iso = self.clock.now().isoformat()
            conn.execute(
                """
                UPDATE opportunities SET
                    title=?, organisation=?, type=?, description=?, topic_tags=?, region=?,
                    eligibility_tags=?, award_value=?, currency=?, award_value_usd_equiv=?,
                    effort_hours_estimate=?, deadline=?, is_rolling=?, url=?, canonical_url=?,
                    dedup_key=?, updated_at=?
                WHERE id=?
                """,
                (
                    title, org, opp_type, desc, json.dumps(topics), region,
                    json.dumps(elig), val, curr, usd_eq, effort,
                    dl_dt.isoformat() if dl_dt else None, 1 if is_rolling else 0,
                    raw_url, canon_url, d_key, now_iso, opp_id,
                ),
            )
            updated = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
            return self._row_to_opp(updated)

    def delete_opportunity(self, opp_id: int) -> None:
        with self._lock, self.connect() as conn:
            cur = conn.execute("DELETE FROM opportunities WHERE id = ?", (opp_id,))
            if cur.rowcount == 0:
                raise NotFoundError(f"Opportunity {opp_id} not found")

    def get_profile(self, profile_id: int = 1) -> UserProfile:
        with self._lock, self.connect() as conn:
            row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Profile {profile_id} not found")
            return UserProfile(
                id=int(row["id"]),
                name=row["name"],
                interest_tags=json.loads(row["interest_tags"]),
                career_stage=row["career_stage"],
                region=row["region"],
                weekly_available_hours=float(row["weekly_available_hours"]),
                preferred_types=json.loads(row["preferred_types"]),
                weights=ProfileWeights(**json.loads(row["weights"])),
                updated_at=self._parse_iso(row["updated_at"]) or self.clock.now(),
            )

    def update_profile(self, data: UserProfileUpdate, profile_id: int = 1) -> UserProfile:
        now_iso = self.clock.now().isoformat()
        norm_tags = {k.strip().lower().replace(" ", "-"): float(v) for k, v in data.interest_tags.items() if k.strip()}
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                UPDATE profiles SET
                    name=?, interest_tags=?, career_stage=?, region=?,
                    weekly_available_hours=?, preferred_types=?, weights=?, updated_at=?
                WHERE id=?
                """,
                (
                    data.name.strip(),
                    json.dumps(norm_tags),
                    data.career_stage.strip().lower(),
                    normalize_region(data.region),
                    float(data.weekly_available_hours),
                    json.dumps(data.preferred_types),
                    json.dumps(data.weights.model_dump()),
                    now_iso,
                    profile_id,
                ),
            )
        return self.get_profile(profile_id)

    def transition_pipeline(
        self,
        opp_id: int,
        to_status: PipelineStatus,
        notes: str = "",
        follow_up_date: str | datetime | None = None,
    ) -> Opportunity:
        follow_dt, _ = parse_deadline(follow_up_date)
        now_iso = self.clock.now().isoformat()
        with self._lock, self.connect() as conn:
            row = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Opportunity {opp_id} not found")
            current_status: PipelineStatus | None = row["pipeline_status"]
            if current_status is None:
                if to_status != "saved":
                    raise InvalidTransitionError(
                        f"Initial pipeline status must be 'saved', got '{to_status}'"
                    )
            else:
                allowed = ALLOWED_TRANSITIONS.get(current_status, set())
                if to_status not in allowed:
                    raise InvalidTransitionError(
                        f"Transition '{current_status}' -> '{to_status}' is not allowed"
                    )
            conn.execute(
                """
                UPDATE opportunities
                SET pipeline_status=?, pipeline_notes=?, follow_up_date=?, updated_at=?
                WHERE id=?
                """,
                (
                    to_status,
                    notes.strip() if notes else row["pipeline_notes"],
                    follow_dt.isoformat() if follow_dt else row["follow_up_date"],
                    now_iso,
                    opp_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO pipeline_history (opportunity_id, from_status, to_status, notes, changed_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (opp_id, current_status, to_status, notes.strip(), now_iso),
            )
            updated = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
            return self._row_to_opp(updated)

    def get_pipeline_history(self, opp_id: int | None = None) -> list[PipelineHistoryEntry]:
        with self._lock, self.connect() as conn:
            if opp_id is not None:
                rows = conn.execute(
                    "SELECT * FROM pipeline_history WHERE opportunity_id = ? ORDER BY id ASC",
                    (opp_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM pipeline_history ORDER BY id ASC").fetchall()
            return [
                PipelineHistoryEntry(
                    id=int(r["id"]),
                    opportunity_id=int(r["opportunity_id"]),
                    from_status=r["from_status"],
                    to_status=r["to_status"],
                    notes=r["notes"],
                    changed_at=self._parse_iso(r["changed_at"]) or self.clock.now(),
                )
                for r in rows
            ]

    def list_saved_searches(self) -> list[SavedSearch]:
        with self._lock, self.connect() as conn:
            rows = conn.execute("SELECT * FROM saved_searches ORDER BY id ASC").fetchall()
            return [
                SavedSearch(
                    id=int(r["id"]),
                    name=r["name"],
                    query_params=json.loads(r["query_params"]),
                    created_at=self._parse_iso(r["created_at"]) or self.clock.now(),
                )
                for r in rows
            ]

    def create_saved_search(self, data: SavedSearchCreate) -> SavedSearch:
        now_iso = self.clock.now().isoformat()
        with self._lock, self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM saved_searches WHERE name = ?", (data.name.strip(),)
            ).fetchone()
            if existing is not None:
                raise DuplicateOpportunityError(f"Saved search '{data.name}' already exists")
            cur = conn.execute(
                "INSERT INTO saved_searches (name, query_params, created_at) VALUES (?, ?, ?)",
                (data.name.strip(), json.dumps(data.query_params), now_iso),
            )
            row = conn.execute("SELECT * FROM saved_searches WHERE id = ?", (cur.lastrowid,)).fetchone()
            return SavedSearch(
                id=int(row["id"]),
                name=row["name"],
                query_params=json.loads(row["query_params"]),
                created_at=self._parse_iso(row["created_at"]) or self.clock.now(),
            )
