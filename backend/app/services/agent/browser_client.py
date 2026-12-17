"""HTTP client for the local Node/Playwright browser worker.

The browser worker is a separate process (``agent/browser-service.mjs``) because
the project's Playwright stack is Node-based (same as the existing browser tests).
It listens on ``JOBPILOT_BROWSER_URL`` (default ``http://127.0.0.1:8791``) and
exposes a small session API. This client is intentionally thin and injectable so
the orchestrator can be unit-tested without launching Chrome.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Protocol

import httpx

from .contracts import FillResult, PageAnalysis, SubmissionResult

DEFAULT_BROWSER_URL = "http://127.0.0.1:8791"


class BrowserUnavailable(RuntimeError):
    """The browser worker is not running / not reachable."""


class BrowserError(RuntimeError):
    """The browser worker returned an error for a specific action."""


class BrowserClientProtocol(Protocol):
    def health(self) -> Dict[str, Any]: ...

    def open_session(self, url: str) -> Dict[str, Any]: ...

    def analyze(self, session_id: str) -> PageAnalysis: ...

    def fill(
        self,
        session_id: str,
        *,
        values: List[Dict[str, str]],
        uploads: Optional[List[Dict[str, str]]] = None,
    ) -> FillResult: ...

    def submit(
        self, session_id: str, *, authorized: bool = False
    ) -> SubmissionResult: ...

    def screenshot(self, session_id: str) -> Optional[str]: ...

    def click(
        self, session_id: str, *, selector: Optional[str] = None, text: Optional[str] = None
    ) -> Dict[str, Any]: ...

    def navigate(self, session_id: str, url: str) -> Dict[str, Any]: ...

    def close(self, session_id: str) -> None: ...


class BrowserClient:
    """Synchronous HTTP client (the worker loop is synchronous)."""

    def __init__(self, base_url: Optional[str] = None, timeout: float = 180.0) -> None:
        self.base_url = (base_url or os.environ.get("JOBPILOT_BROWSER_URL") or DEFAULT_BROWSER_URL).rstrip("/")
        self.timeout = timeout

    # -- internals ---------------------------------------------------------
    def _request(self, method: str, path: str, *, json: Optional[Dict[str, Any]] = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.request(method, url, json=json)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise BrowserUnavailable(
                f"Browser worker is not running at {self.base_url}. Start it with Start-JobPilot.ps1 "
                "(or `node agent/browser-service.mjs`)."
            ) from exc
        except httpx.HTTPError as exc:
            raise BrowserUnavailable(f"Browser worker request failed ({type(exc).__name__}).") from exc
        if response.status_code >= 400:
            detail = ""
            try:
                payload = response.json()
                detail = str(payload.get("error") or payload.get("detail") or "")
            except ValueError:
                detail = response.text[:300]
            raise BrowserError(detail or f"Browser worker returned HTTP {response.status_code}")
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {}

    # -- public API --------------------------------------------------------
    def health(self) -> Dict[str, Any]:
        try:
            return self._request("GET", "/health")
        except BrowserUnavailable:
            return {"healthy": False, "error": "browser worker not running", "url": self.base_url}

    def open_session(self, url: str) -> Dict[str, Any]:
        """Open a URL in a fresh isolated browser context.

        Returns ``{"session_id": str, "page": PageAnalysis}``.
        """
        data = self._request("POST", "/sessions", json={"url": url})
        page = PageAnalysis.from_dict(data.get("page") or {})
        return {"session_id": data.get("session_id") or "", "page": page}

    def analyze(self, session_id: str) -> PageAnalysis:
        data = self._request("POST", f"/sessions/{session_id}/analyze", json={})
        return PageAnalysis.from_dict(data.get("page") or data)

    def fill(
        self,
        session_id: str,
        *,
        values: List[Dict[str, str]],
        uploads: Optional[List[Dict[str, str]]] = None,
    ) -> FillResult:
        data = self._request(
            "POST",
            f"/sessions/{session_id}/fill",
            json={"values": values, "uploads": uploads or []},
        )
        page = data.get("page")
        return FillResult(
            ok=bool(data.get("ok")),
            filled=int(data.get("filled") or 0),
            failed=[f for f in (data.get("failed") or []) if isinstance(f, dict)],
            page=PageAnalysis.from_dict(page) if page else None,
            message=str(data.get("message") or ""),
        )

    def submit(self, session_id: str, *, authorized: bool = False) -> SubmissionResult:
        """Click the final submit button. ``authorized`` is required by the service.

        The service never bypasses CAPTCHA/MFA; it reports ``blocked_reason``.
        """
        data = self._request(
            "POST",
            f"/sessions/{session_id}/submit",
            json={"authorized": bool(authorized)},
        )
        return SubmissionResult(
            submitted=bool(data.get("submitted")),
            confirmation_detected=bool(data.get("confirmation_detected")),
            confirmation_text=str(data.get("confirmation_text") or ""),
            reference=data.get("reference"),
            final_url=data.get("final_url"),
            evidence_path=data.get("evidence_path"),
            blocked_reason=data.get("blocked_reason"),
            raw=data.get("raw") or {},
        )

    def screenshot(self, session_id: str) -> Optional[str]:
        data = self._request("POST", f"/sessions/{session_id}/screenshot", json={})
        return data.get("path")

    def click(
        self, session_id: str, *, selector: Optional[str] = None, text: Optional[str] = None
    ) -> Dict[str, Any]:
        """Advance a multi-step form (Next/Continue) and return the new page.

        The browser service refuses to click final submit controls here; final
        submission only happens through :meth:`submit` with ``authorized=True``.
        """
        data = self._request(
            "POST",
            f"/sessions/{session_id}/click",
            json={"selector": selector, "text": text},
        )
        page = data.get("page")
        return {
            "ok": bool(data.get("ok")),
            "error": data.get("error"),
            "clicked": data.get("clicked"),
            "page": PageAnalysis.from_dict(page) if page else None,
        }

    def navigate(self, session_id: str, url: str) -> Dict[str, Any]:
        """Navigate the existing session (used when a human completes a check and
        the assistant must re-read the page). Only http/https is allowed."""
        data = self._request("POST", f"/sessions/{session_id}/navigate", json={"url": url})
        page = data.get("page")
        return {
            "ok": bool(data.get("ok")),
            "error": data.get("error"),
            "page": PageAnalysis.from_dict(page) if page else None,
        }

    def close(self, session_id: str) -> None:
        try:
            self._request("POST", f"/sessions/{session_id}/close", json={})
        except (BrowserUnavailable, BrowserError):
            # Closing is best-effort; a dead worker means the session is gone too.
            return
