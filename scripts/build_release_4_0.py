"""Build the 4.0.0 source and Chrome extension release ZIPs + SHA-256.

Excludes: VCS metadata, dependencies, caches, local databases, logs, tmp,
.env files, real user artifacts and prior release ZIPs.
"""
from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "releases"
OUT.mkdir(exist_ok=True)
VERSION = "4.0.0"

EXCLUDE_DIRS = {
    ".git", ".github", ".pytest_cache", ".tmp", "tmp", "__pycache__",
    "node_modules", ".venv", "venv", ".next", "dist", "data", "artifacts",
    "chrome-test-profile", "releases", "tmp", ".mypy_cache", ".ruff_cache", "agent-uploads",
    "coverage", "htmlcov", ".turbo", "tmp",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".db", ".sqlite", ".sqlite3", ".enc", ".tmp"}
EXCLUDE_NAMES = {".env", "nul", ".DS_Store", "Thumbs.db"}
EXCLUDE_PREFIXES = ("tmp", ".tmp", "backend/data", "frontend/.next", "apps/extension/dist")


def should_skip(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    parts = set(rel.parts)
    if parts & EXCLUDE_DIRS:
        return True
    if path.name in EXCLUDE_NAMES:
        return True
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return True
    text = str(rel).replace("\\", "/")
    if any(text == p or text.startswith(p + "/") for p in EXCLUDE_PREFIXES):
        return True
    if path.name.startswith(".env") and path.name != ".env.example":
        return True
    if "__pycache__" in parts:
        return True
    return False


def zip_tree(archive: Path, source: Path, *, root_in_zip: str, skip=should_skip) -> int:
    count = 0
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(source.rglob("*")):
            if not path.is_file() or skip(path):
                continue
            rel = path.relative_to(ROOT)
            arcname = f"{root_in_zip}/{rel.as_posix()}"
            zf.write(path, arcname)
            count += 1
    return count


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    force = "--force" in sys.argv

    # 1) Source archive
    source_zip = OUT / f"jobpilot-pro-{VERSION}-source.zip"
    if source_zip.exists() and not force:
        raise SystemExit(
            f"Refusing to overwrite existing artifact: {source_zip} (pass --force to rebuild 4.0.0 outputs)"
        )
    files = zip_tree(source_zip, ROOT, root_in_zip=f"jobpilot-pro-{VERSION}")

    # 2) Chrome extension archive — the full-featured app under apps/extension
    ext_src = ROOT / "apps" / "extension" / "dist"
    ext_zip = OUT / f"jobpilot-pro-{VERSION}-chrome-extension.zip"
    if ext_zip.exists() and not force:
        raise SystemExit(
            f"Refusing to overwrite existing artifact: {ext_zip} (pass --force to rebuild 4.0.0 outputs)"
        )
    if not ext_src.is_dir():
        raise SystemExit("apps/extension/dist is missing; run its build first")
    with zipfile.ZipFile(ext_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(ext_src.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(ext_src).as_posix())
    ext_files = len(zipfile.ZipFile(ext_zip).namelist())

    checksums = {}
    for artifact in (source_zip, ext_zip):
        digest = sha256(artifact)
        checksums[artifact.name] = digest
        (OUT / f"{artifact.name}.sha256").write_text(
            f"{digest}  {artifact.name}\n", encoding="utf-8"
        )

    combined = OUT / f"jobpilot-pro-{VERSION}-SHA256SUMS.txt"
    combined.write_text(
        "\n".join(f"{digest}  {name}" for name, digest in checksums.items()) + "\n",
        encoding="utf-8",
    )

    report = {
        "version": VERSION,
        "source_zip": str(source_zip),
        "source_files": files,
        "extension_zip": str(ext_zip),
        "extension_files": ext_files,
        "sha256": checksums,
        "extension_manifest": json.loads((ext_src / "manifest.json").read_text(encoding="utf-8")),
    }
    (OUT / f"jobpilot-pro-{VERSION}-release-manifest.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in report.items() if k != "extension_manifest"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())