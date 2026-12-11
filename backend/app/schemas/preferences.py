"""CandidatePreferences schemas."""

import json
import math
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_ALLOWED_WEIGHT_KEYS = {
    "skills_match",
    "experience_match",
    "responsibilities_match",
    "designation_match",
    "industry_match",
    "location_match",
    "compensation_match",
    "career_growth_match",
    "education_match",
}


class PreferencesUpdate(BaseModel):
    max_job_age_days: Optional[int] = Field(default=None, ge=1, le=30)
    remote_allowed: Optional[bool] = None
    min_salary: Optional[int] = Field(default=None, ge=0)
    max_salary: Optional[int] = Field(default=None, ge=0)
    min_experience: Optional[int] = Field(default=None, ge=0, le=60)
    max_experience: Optional[int] = Field(default=None, ge=0, le=60)
    preferred_locations: Optional[str] = Field(default=None, max_length=2048)
    employment_types: Optional[str] = Field(default=None, max_length=1024)
    required_skills: Optional[str] = Field(default=None, max_length=2048)
    company_exclusions: Optional[str] = Field(default=None, max_length=2048)
    industry_exclusions: Optional[str] = Field(default=None, max_length=2048)
    required_technologies: Optional[str] = Field(default=None, max_length=1024)
    seniority: Optional[str] = Field(default=None, max_length=128)
    target_designations: Optional[str] = Field(default=None, max_length=2048)
    matching_weights_json: Optional[str] = Field(default=None, max_length=2048)
    auto_apply: Optional[bool] = None
    max_applications_per_run: Optional[int] = Field(default=None, ge=1, le=50)
    max_applications_per_day: Optional[int] = Field(default=None, ge=1, le=100)
    delay_between_applications_seconds: Optional[int] = Field(default=None, ge=0, le=3600)
    pause_on_captcha: Optional[bool] = None
    pause_on_auth: Optional[bool] = None
    approval_required: Optional[bool] = None

    @field_validator("matching_weights_json")
    @classmethod
    def check_weights_json(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return v
        def _reject_constant(token: str) -> None:
            raise ValueError(f"Unsupported non-finite constant in matching_weights_json: {token}")
        try:
            parsed = json.loads(v, parse_constant=_reject_constant)
        except ValueError as exc:
            raise ValueError("matching_weights_json must be valid JSON") from exc
        if not isinstance(parsed, dict) or not parsed:
            raise ValueError("matching_weights_json must be a non-empty JSON object")
        for key, val in parsed.items():
            if not isinstance(key, str) or key not in _ALLOWED_WEIGHT_KEYS:
                raise ValueError(f"Unknown matching weight key: {key!r}")
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)) or val < 0:
                raise ValueError("matching_weights_json values must be finite non-negative numbers")
        if sum(float(x) for x in parsed.values()) <= 0:
            raise ValueError("matching_weights_json sum must be positive")
        return json.dumps({k: float(val) for k, val in parsed.items()})

    @model_validator(mode="after")
    def check_ranges(self) -> "PreferencesUpdate":
        if self.min_salary is not None and self.max_salary is not None and self.min_salary > self.max_salary:
            raise ValueError("min_salary cannot exceed max_salary")
        if self.min_experience is not None and self.max_experience is not None and self.min_experience > self.max_experience:
            raise ValueError("min_experience cannot exceed max_experience")
        return self


class PreferencesRead(BaseModel):
    id: int
    user_id: int
    max_job_age_days: int = 7
    remote_allowed: bool = True
    min_salary: Optional[int] = None
    max_salary: Optional[int] = None
    min_experience: Optional[int] = None
    max_experience: Optional[int] = None
    preferred_locations: str = ""
    employment_types: str = ""
    required_skills: str = ""
    company_exclusions: str = ""
    industry_exclusions: str = ""
    required_technologies: str = ""
    seniority: str = ""
    auto_apply: bool = False
    max_applications_per_run: int = 5
    max_applications_per_day: int = 12
    delay_between_applications_seconds: int = 8
    pause_on_captcha: bool = True
    pause_on_auth: bool = True
    approval_required: bool = True
    target_designations: str = ""
    matching_weights_json: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

