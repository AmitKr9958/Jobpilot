"""Agent service package (JobPilot 4.0).

Submodules:
    contracts       shared dataclasses/enums (stable, do not change casually)
    knowledge       provenance-tracked professional facts
    screening       question classification + answer generation/validation
    sheets          Google Sheets queue (OAuth + REST, mock mode)
    browser_client  HTTP client for the local Node browser worker
    aiclient        thin Ollama/OpenAI-compatible wrapper for the agent
    queue           sheet -> local queue sync, dedupe, claim/lease
    eligibility     explainable match score + eligibility gate
    submission      validation policy, submit, confirmation, duplicate prevention
    worker          sequential state machine + heartbeat + recovery
    service         façade used by the API router
"""

from . import (  # noqa: F401
    browser_client,
    contracts,
    knowledge,
    screening,
    sheets,
)

__all__ = ["contracts", "knowledge", "screening", "sheets", "browser_client"]
