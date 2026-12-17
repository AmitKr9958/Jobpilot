"""Bulk application-link API.

Two endpoints, both authenticated:

* ``POST /links/parse`` — dry run. Turns pasted text into rows (portal, company
  hint, dedupe) without touching the database.
* ``POST /links/queue`` — parse and import into the human-assisted queue. The
  import is idempotent: re-posting the same list reports ``created: 0``.

Nothing here submits anything; queued links still go through the existing
assisted workflow (open → prepare → human review → validated submit).
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core import dependency
from ..db.session import get_db
from ..services import links
from ..services.agent import assisted

router = APIRouter(prefix="/links", tags=["Application Links"])


class LinkRequest(BaseModel):
    text: str = Field(default="", description="Free text containing job URLs")
    urls: Optional[List[str]] = Field(default=None, description="Explicit URL list")


class ParseResponse(BaseModel):
    total: int
    by_portal: dict
    items: List[dict]


@router.post("/parse", response_model=ParseResponse)
def parse_links(
    request: LinkRequest,
    current: dict = Depends(dependency.get_current_user),
):
    rows = links.build_rows(request.text, request.urls)
    return {"total": len(rows), "by_portal": links.summarize(rows), "items": rows}


@router.post("/queue", status_code=status.HTTP_201_CREATED)
def queue_links(
    request: LinkRequest,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    rows = links.build_rows(request.text, request.urls)
    if not rows:
        return {"parsed": 0, "by_portal": {}, "created": 0, "updated": 0, "skipped": 0, "errors": []}
    result = assisted.import_items(db, current["user"].id, rows)
    db.commit()
    return {"parsed": len(rows), "by_portal": links.summarize(rows), **result}
