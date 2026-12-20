"""Pydantic v2 domain models and deterministic clock abstraction."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Protocol

from pydantic import BaseModel, Field, field_validator

OpportunityType = Literal[
    "grant",
    "fellowship",
    "internship",
    "competition",
    "event",
    "scholarship",
]

PipelineStatus = Literal[
    "saved",
    "preparing",
    "applied",
    "interview",
    "accepted",
    "rejected",
    "withdrawn",
]

ALLOWED_TRANSITIONS: dict[PipelineStatus, set[PipelineStatus]] = {
    "saved": {"preparing", "applied", "withdrawn"},
    "preparing": {"applied", "withdrawn", "saved"},
    "applied": {"interview", "rejected", "withdrawn", "accepted"},
    "interview": {"accepted", "rejected", "withdrawn"},
    "accepted": {"withdrawn"},
    "rejected": set(),
    "withdrawn": {"saved"},
}


class Clock(Protocol):
    """Abstract UTC clock for deterministic deadline and reminder calculations."""

    def now(self) -> datetime: ...


class SystemClock:
    """Real UTC wall clock."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FixedClock:
    """Deterministic fixed UTC clock for tests and evaluation."""

    def __init__(self, fixed_now: datetime) -> None:
        if fixed_now.tzinfo is None:
            fixed_now = fixed_now.replace(tzinfo=timezone.utc)
        self._now = fixed_now.astimezone(timezone.utc)

    def now(self) -> datetime:
        return self._now


class ProfileWeights(BaseModel):
    """Weights for the 6 explainable ranking criteria."""

    topic_fit: float = Field(default=0.32, ge=0.0, le=10.0)
    eligibility_match: float = Field(default=0.20, ge=0.0, le=10.0)
    deadline_urgency: float = Field(default=0.18, ge=0.0, le=10.0)
    effort_fit: float = Field(default=0.10, ge=0.0, le=10.0)
    value: float = Field(default=0.12, ge=0.0, le=10.0)
    type_preference: float = Field(default=0.08, ge=0.0, le=10.0)

    def normalized(self) -> dict[str, float]:
        raw = {
            "topic_fit": self.topic_fit,
            "eligibility_match": self.eligibility_match,
            "deadline_urgency": self.deadline_urgency,
            "effort_fit": self.effort_fit,
            "value": self.value,
            "type_preference": self.type_preference,
        }
        total = sum(raw.values())
        if total <= 0.0:
            n = len(raw)
            return {k: 1.0 / n for k in raw}
        return {k: v / total for k, v in raw.items()}


class UserProfile(BaseModel):
    """Student profile used for explainable opportunity ranking."""

    id: int = 1
    name: str = Field(default="Student Profile", min_length=1, max_length=120)
    interest_tags: dict[str, float] = Field(
        default_factory=lambda: {"climate": 1.0, "clean-energy": 0.9, "circular-economy": 0.8}
    )
    career_stage: str = Field(default="undergraduate", min_length=1, max_length=60)
    region: str = Field(default="global", min_length=1, max_length=80)
    weekly_available_hours: float = Field(default=10.0, gt=0.0, le=100.0)
    preferred_types: list[OpportunityType] = Field(
        default_factory=lambda: ["fellowship", "grant", "internship"]
    )
    weights: ProfileWeights = Field(default_factory=ProfileWeights)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class UserProfileUpdate(BaseModel):
    """Request body for updating a user profile."""

    name: str = Field(min_length=1, max_length=120)
    interest_tags: dict[str, float] = Field(default_factory=dict)
    career_stage: str = Field(min_length=1, max_length=60)
    region: str = Field(min_length=1, max_length=80)
    weekly_available_hours: float = Field(gt=0.0, le=100.0)
    preferred_types: list[OpportunityType] = Field(default_factory=list)
    weights: ProfileWeights = Field(default_factory=ProfileWeights)


class OpportunityCreate(BaseModel):
    """Input payload for creating or importing an opportunity."""

    title: str = Field(min_length=1, max_length=240)
    organisation: str = Field(min_length=1, max_length=200)
    type: OpportunityType
    description: str = Field(default="", max_length=8000)
    topic_tags: list[str] = Field(default_factory=list)
    region: str = Field(default="global", min_length=1, max_length=80)
    eligibility_tags: list[str] = Field(default_factory=list)
    award_value: float = Field(default=0.0, ge=0.0)
    currency: str = Field(default="USD", min_length=3, max_length=6)
    effort_hours_estimate: float = Field(default=10.0, ge=0.0, le=5000.0)
    deadline: str | datetime | None = None
    is_rolling: bool = False
    posted_date: str | datetime | None = None
    url: str = Field(default="", max_length=1000)
    source: str = Field(default="manual", max_length=100)
    is_sample: bool = False

    @field_validator("title", "organisation")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("must not be blank")
        return s


class OpportunityUpdate(BaseModel):
    """Partial update payload for an existing opportunity."""

    title: str | None = Field(default=None, min_length=1, max_length=240)
    organisation: str | None = Field(default=None, min_length=1, max_length=200)
    type: OpportunityType | None = None
    description: str | None = Field(default=None, max_length=8000)
    topic_tags: list[str] | None = None
    region: str | None = Field(default=None, min_length=1, max_length=80)
    eligibility_tags: list[str] | None = None
    award_value: float | None = Field(default=None, ge=0.0)
    currency: str | None = Field(default=None, min_length=3, max_length=6)
    effort_hours_estimate: float | None = Field(default=None, ge=0.0, le=5000.0)
    deadline: str | datetime | None = None
    is_rolling: bool | None = None
    url: str | None = Field(default=None, max_length=1000)


class Opportunity(BaseModel):
    """Persisted normalized opportunity."""

    id: int
    title: str
    organisation: str
    type: OpportunityType
    description: str
    topic_tags: list[str]
    region: str
    eligibility_tags: list[str]
    award_value: float
    currency: str
    award_value_usd_equiv: float
    effort_hours_estimate: float
    deadline: datetime | None
    is_rolling: bool
    posted_date: datetime | None
    url: str
    canonical_url: str
    source: str
    is_sample: bool = False
    pipeline_status: PipelineStatus | None = None
    pipeline_notes: str = ""
    follow_up_date: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PipelineTransitionRequest(BaseModel):
    """Body for POST /api/pipeline/{id}/transition."""

    to_status: PipelineStatus
    notes: str = Field(default="", max_length=2000)
    follow_up_date: str | datetime | None = None


class PipelineHistoryEntry(BaseModel):
    """Audit row for a pipeline transition."""

    id: int
    opportunity_id: int
    from_status: PipelineStatus | None
    to_status: PipelineStatus
    notes: str
    changed_at: datetime


class RankingCriterion(BaseModel):
    """Per-criterion contribution to the overall [0,1] score."""

    criterion: str
    raw_score: float
    weight: float
    contribution: float
    detail: str


class RankedOpportunity(BaseModel):
    """Opportunity paired with its explainable ranking breakdown."""

    opportunity: Opportunity
    total_score: float
    eligible: bool
    excluded_reason: str | None = None
    criteria: list[RankingCriterion]
    explanation: str


class ImportErrorRow(BaseModel):
    """Quarantined row from CSV/JSON/ICS import."""

    row_number: int
    error: str
    raw_preview: str


class ImportReport(BaseModel):
    """Summary of an import operation."""

    format: Literal["csv", "json", "ics"]
    imported: int
    duplicates_skipped: int
    quarantined: int
    errors: list[ImportErrorRow] = Field(default_factory=list)


class SavedSearchCreate(BaseModel):
    """Saved filter query."""

    name: str = Field(min_length=1, max_length=120)
    query_params: dict[str, str] = Field(default_factory=dict)


class SavedSearch(BaseModel):
    """Persisted saved search."""

    id: int
    name: str
    query_params: dict[str, str]
    created_at: datetime
