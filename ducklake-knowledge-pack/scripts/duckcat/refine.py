from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .utils import ensure_dir


def refine_catalog(catalog: Path, instruction: str, target: str | None = None) -> Path:
    ensure_dir(catalog)
    session_path = catalog / "refine_session.json"
    if session_path.exists():
        try:
            session = json.loads(session_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            session = {"events": []}
    else:
        session = {"events": []}
    trajectory = {}
    trajectory_path = catalog / "trajectory.json"
    if trajectory_path.exists():
        try:
            trajectory = json.loads(trajectory_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            trajectory = {}
    target_asset = None
    if target:
        target_path = Path(target)
        if len(target_path.parts) >= 2 and target_path.parts[-2] == "assets":
            target_asset = target_path.stem
        else:
            target_asset = target_path.stem
    routes = trajectory.get("routes", {}).get(target_asset, []) if target_asset else []
    event = {
        "time": datetime.now(timezone.utc).isoformat(),
        "instruction": instruction,
        "target": target,
        "target_asset": target_asset,
        "grounding_routes": routes,
        "status": "recorded",
        "note": "Snapshot-sensitive fact changes require rediscovery/enrich.",
    }
    session.setdefault("events", []).append(event)
    session_path.write_text(json.dumps(session, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if target:
        target_path = catalog / target
        if target_path.exists() and target_path.suffix == ".md":
            with target_path.open("a", encoding="utf-8") as handle:
                route_notes = "".join(
                    f"- Grounding: `{route.get('path')}` score `{route.get('score')}` ({route.get('reason')})\n"
                    for route in routes
                )
                handle.write(
                    "\n<!-- duckcat:manual -->\n"
                    "## Refinement Notes\n"
                    f"- {instruction}\n"
                    + route_notes
                    + "- Snapshot-sensitive factual changes require `duckcat enrich`.\n"
                )
    return session_path
