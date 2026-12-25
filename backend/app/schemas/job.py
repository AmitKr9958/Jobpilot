"""Jobs & job-matching schemas (the heart of the discovery + scoring API)."""



from datetime import date, datetime
from .base import BaseResponse
from typing import Optional
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, ConfigDict, field_validator


def _validate_http_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL must use http:// or https://")
    return cleaned


class JobCreate(BaseModel):
    company_id: Optional[int] = None
    company_name: Optional[str] = None
    source: str
    extern_id: Optional[str] = None
    title: str
    location: Optional[str] = None
    remote_allowed: bool = False
    employment_type: Optional[str] = None
    salary_range: Optional[str] = None
    experience_min: Optional[int] = None
    experience_max: Optional[int] = None
    seniority: Optional[str] = None
    job_description: Optional[str] = None
    url: str
    career_url: Optional[str] = None
    posted_date: Optional[str] = None
    expires_date: Optional[str] = None
    job_status: str = "active"
    metadata_json: Optional[str] = None  # raw source payload for later re-fetch

    @field_validator("url", "career_url")
    @classmethod
    def check_urls(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        res = _validate_http_url(v)
        if res is None:
            raise ValueError("URL must not be empty")
        return res


class JobUpdate(BaseModel):
    title: Optional[str] = None
    location: Optional[str] = None
    remote_allowed: Optional[bool] = None
    employment_type: Optional[str] = None
    salary_range: Optional[str] = None
    experience_min: Optional[int] = None
    experience_max: Optional[int] = None
    seniority: Optional[str] = None
    job_description: Optional[str] = None
    url: Optional[str] = None
    career_url: Optional[str] = None
    posted_date: Optional[str] = None
    expires_date: Optional[str] = None
    job_status: Optional[str] = None
    source_reviewed: Optional[bool] = None

    @field_validator("url", "career_url")
    @classmethod
    def check_urls(cls, v: Optional[str]) -> Optional[str]:
        return _validate_http_url(v)


class JobRead(BaseModel):
    id: int
    extern_id: Optional[str] = None
    company_id: Optional[int] = None
    company_name: Optional[str] = None
    source: str
    title: str
    location: Optional[str] = None
    remote_allowed: bool
    employment_type: Optional[str] = None
    salary_range: Optional[str] = None
    experience_min: Optional[int] = None
    experience_max: Optional[int] = None
    seniority: Optional[str] = None
    job_description: Optional[str] = None
    url: str
    career_url: Optional[str] = None
    posted_date: Optional[date] = None
    expires_date: Optional[date] = None
    job_status: str = "active"
    source_reviewed: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)



class JobList(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[JobRead]


class MatchScoreRead(BaseModel):
    skills_match: float
    experience_match: float
    responsibilities_match: float
    designation_match: float
    industry_match: float
    location_match: float
    compensation_match: float
    career_growth_match: float
    education_match: float = 0.0
    skills_matched: Optional[str] = None
    skills_missing: Optional[str] = None
    missing_optional_skills: Optional[str] = None
    rationale: Optional[str] = None
    recommendation: Optional[str] = None
    weighting_version: str = "default_v1"


class JobMatchRead(BaseModel):
    job_id: int
    user_id: int
    match_score: float
    match_percent: float
    subscores: MatchScoreRead
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)



class MatchResult(JobMatchRead):
    job: Optional[JobRead] = None
    explanation: Optional[str] = None


class RecommendedJob(BaseModel):
    """A registry job ranked for the authenticated candidate."""

    job: JobRead
    match: JobMatchRead


class JobDuplicate(BaseModel):
    """A potential duplicate of a job, with evidence. Never auto-merged."""

    job: JobRead
    decision: str
    score: float
    evidence: list[str] = Field(default_factory=list)


class JobBulkCreate(BaseModel):
    jobs: list[JobCreate]


class JobBulkFailure(BaseModel):
    index: int
    url: Optional[str] = None
    title: Optional[str] = None
    reason: str


class JobBulkCreateOut(BaseModel):
    created: list[JobRead]
    failed: list[JobBulkFailure]
    created_count: int
    failed_count: int


class RecentlyViewedJobRead(BaseModel):
    job: JobRead
    viewed_at: datetime


class JobSearch(BaseModel):
    """Search request body (all fields optional).

    This is the single public search schema.  ``schemas/job_search.py`` is a
    legacy duplicate and is intentionally not re-exported.
    """
    keywords: Optional[str] = None
    title: Optional[str] = None
    company: Optional[str] = None
    industry: Optional[str] = None
    location: Optional[str] = None
    remote: Optional[bool] = None
    on_site: Optional[bool] = None
    hybrid: Optional[bool] = None
    employment_type: Optional[str] = None
    min_experience: Optional[int] = None
    max_experience: Optional[int] = None
    min_salary: Optional[float] = None
    max_salary: Optional[float] = None
    skills: Optional[str] = None
    technology_stack: Optional[str] = None
    posted_after: Optional[str] = None
    company_size: Optional[str] = None
    seniority: Optional[str] = None
    description_keywords: Optional[str] = None


class JobDeleted(BaseResponse):
    id: int
    is_deleted: bool


class JobDiscoverIn(BaseModel):
    """Request a live pull from the configured public job sources."""

    keywords: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=200)
    sources: list[str] = Field(
        default_factory=lambda: ["arbeitnow", "remotive", "himalayas"],
        max_length=5,
    )
    limit: int = Field(default=50, ge=1, le=100)


class JobDiscoverOut(BaseModel):
    jobs: list[JobRead]
    created: int
    existing: int
    unavailable: list[dict[str, str]] = Field(default_factory=list)
    sources: dict[str, int] = Field(default_factory=dict)
    attribution: list[str] = Field(default_factory=list)


class JobMatchBatchIn(BaseModel):
    job_ids: list[int] = Field(min_length=1, max_length=50)
    recompute: bool = False


class JobMatchBatchOut(BaseModel):
    matches: list[JobMatchRead]
    missing_job_ids: list[int] = Field(default_factory=list)
