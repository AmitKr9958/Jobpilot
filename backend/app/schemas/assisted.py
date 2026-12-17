"""Schemas for the human-assisted application workflow (Phase 5)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class AssistedImportRow(BaseModel):
    model_config = ConfigDict(extra="allow")

    url: str = Field(min_length=8, max_length=2048)
    company: Optional[str] = Field(default=None, max_length=512)
    title: Optional[str] = Field(default=None, max_length=512)
    portal_type: Optional[str] = Field(default=None, max_length=64)
    match_score: Optional[float] = None
    external_id: Optional[str] = Field(default=None, max_length=128)


class AssistedImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: List[AssistedImportRow] = Field(min_length=1, max_length=500)


class AssistedPauseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Optional[str] = Field(default=None, max_length=1000)


class AssistedFollowupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Optional[str] = Field(default=None, max_length=2000)


class AssistedSeedFixturesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(default="http://127.0.0.1:8792", max_length=2048)


class AssistedActionOut(BaseModel):
    ok: bool = True
    detail: Optional[str] = None
    data: Optional[Dict[str, Any]] = None


class AssistedTrackerImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=3, max_length=1024)
    dry_run: bool = False
