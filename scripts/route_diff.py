"""Compare the deployed OpenAPI surface with the local application's routes."""
from __future__ import annotations

import json
import os
import sys
import urllib.request

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

URL = os.environ.get(
    "HOSTED_API", "https://jobpilot-pro-api-staging.onrender.com"
).rstrip("/") + "/openapi.json"

with urllib.request.urlopen(URL, timeout=40) as fh:
    deployed_doc = json.load(fh)
deployed = set(deployed_doc["paths"])

from app.main import app  # noqa: E402

local_doc = app.openapi()
local = set(local_doc["paths"])

print(f"deployed: {len(deployed)} paths (version {deployed_doc['info'].get('version')})")
print(f"local   : {len(local)} paths (version {local_doc['info'].get('version')})")
missing_deployed = sorted(local - deployed)
extra_deployed = sorted(deployed - local)
print(f"\nMISSING ON DEPLOYED ({len(missing_deployed)}):")
for p in missing_deployed:
    print("  -", p)
print(f"\nONLY ON DEPLOYED ({len(extra_deployed)}):")
for p in extra_deployed:
    print("  +", p)

out = os.environ.get("QA_OUT", "route_diff.json")
with open(out, "w", encoding="utf-8") as fh:
    json.dump({"deployed": sorted(deployed), "local": sorted(local),
               "missing_on_deployed": missing_deployed,
               "only_on_deployed": extra_deployed}, fh, indent=2)
print("\nwrote", out)
