"""Request/response schemas for the autonomous application agent API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class AgentSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_submit: Optional[bool] = None
    headless: Optional[bool] = None
    ai_model: Optional[str] = Field(default=None, max_length=128)
    ai_provider_config_id: Optional[int] = None
    max_attempts: Optional[int] = Field(default=None, ge=1, le=10)
    daily_submission_limit: Optional[int] = Field(default=None, ge=1, le=200)
    browser_timeout_seconds: Optional[int] = Field(default=None, ge=30, le=600)
    sheets_tab: Optional[str] = Field(default=None, max_length=128)
    sheets_enabled: Optional[bool] = None
    sheets_spreadsheet_id: Optional[str] = Field(default=None, max_length=256)


class AgentJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=8, max_length=2048)
    company: Optional[str] = Field(default=None, max_length=512)
    title: Optional[str] = Field(default=None, max_length=512)
    location: Optional[str] = Field(default=None, max_length=512)
    description: Optional[str] = Field(default=None, max_length=20000)
    employment_type: Optional[str] = Field(default=None, max_length=128)
    salary_range: Optional[str] = Field(default=None, max_length=256)
    priority: Optional[str] = Field(default=None, max_length=16)
    external_job_id: Optional[str] = Field(default=None, max_length=256)


class SheetsSpreadsheetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spreadsheet_id: str = Field(min_length=8, max_length=256)


class SheetsOAuthCallbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=4, max_length=4096)
    redirect_uri: Optional[str] = Field(default=None, max_length=2048)


class MissingInfoResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=8000)
    approve_as_fact: bool = False


class FactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=2, max_length=64)
    key: str = Field(min_length=1, max_length=128)
    value: Any
    display_value: Optional[str] = Field(default=None, max_length=8000)
    status: Optional[str] = Field(default=None, max_length=32)
    source_document: Optional[str] = Field(default=None, max_length=512)


class FactUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Optional[Any] = None
    display_value: Optional[str] = Field(default=None, max_length=8000)
    status: Optional[str] = Field(default=None, max_length=32)


class WorkerActionOut(BaseModel):
    started: Optional[bool] = None
    stopped: Optional[bool] = None
    paused: Optional[bool] = None
    resumed: Optional[bool] = None
    emergency_stop: Optional[bool] = None
    detail: Optional[str] = None
    worker: Optional[Dict[str, Any]] = None


class AgentRunOnceOut(BaseModel):
    processed: int = 0
    skipped_reason: Optional[str] = None
    recovered: Optional[int] = None
    results: List[Dict[str, Any]] = Field(default_factory=list)
