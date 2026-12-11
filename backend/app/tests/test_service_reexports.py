"""Guard: every ``services.<name>`` used by the API layer must exist.

The routers call ``services.<function>`` through the compatibility re-exports in
``app/services/__init__.py`` (and a couple of legacy aliases).  A missing
re-export is invisible to the type checker and to unit tests that import the
function directly, but it raises ``AttributeError`` at request time and surfaces
to the user as HTTP 500.  That is exactly how ``POST /api/v1/search-history``
broke: ``services.search_history_add`` was never re-exported.

This test fails as soon as a router references a service attribute that the
package does not expose, so the defect class cannot come back.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from backend.app import services

APP_ROOT = Path(services.__file__).resolve().parent.parent  # backend/app
API_ROOT = APP_ROOT / "api"

# ``from ..services.scheduler import ...`` style references are imports of a
# submodule (valid on its own), not attribute lookups on the package.
_IMPORT_CONTEXT = re.compile(r"^\s*(from|import)\b")


def _services_attributes_used(path: Path) -> set[str]:
    used: set[str] = set()
    source = path.read_text(encoding="utf-8")
    for line in source.splitlines():
        if _IMPORT_CONTEXT.match(line):
            continue
        for match in re.finditer(r"\b(?:services|svc)\.([A-Za-z_][A-Za-z0-9_]*)", line):
            used.add(match.group(1))
    return used


@pytest.mark.parametrize("router", sorted(API_ROOT.glob("*.py")), ids=lambda p: p.name)
def test_router_service_references_are_exported(router: Path) -> None:
    missing = sorted(
        name for name in _services_attributes_used(router) if not hasattr(services, name)
    )
    assert not missing, (
        f"{router.name} calls services.{' / services.'.join(missing)} but package "
        "app.services does not re-export it; add it to app/services/__init__.py"
    )


def test_services_package_imports_cleanly() -> None:
    # Importing must not raise, and the compatibility surface must be populated.
    assert services.__all__, "services.__all__ must not be empty"
    for name in services.__all__:
        assert hasattr(services, name), f"services.__all__ lists missing attribute {name!r}"


def test_api_modules_parse() -> None:
    """A syntax error in any router would only surface at app startup."""
    for path in sorted(API_ROOT.glob("*.py")):
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
