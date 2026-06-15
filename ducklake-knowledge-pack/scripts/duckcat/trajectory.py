from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .utils import ensure_dir


class Trajectory:
    def __init__(self, catalog: Path):
        self.catalog = catalog
        self.path = catalog / "trajectory.json"
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        return {"version": 1, "events": [], "executed_sql": [], "generated_files": []}

    def event(self, kind: str, **payload: Any) -> None:
        self.data.setdefault("events", []).append(
            {"time": datetime.now(timezone.utc).isoformat(), "kind": kind, **payload}
        )

    def sql(self, statement: str, status: str, **payload: Any) -> None:
        self.data.setdefault("executed_sql", []).append(
            {
                "time": datetime.now(timezone.utc).isoformat(),
                "status": status,
                "statement": statement,
                **payload,
            }
        )

    def generated(self, path: Path) -> None:
        rel = path.as_posix()
        files = self.data.setdefault("generated_files", [])
        if rel not in files:
            files.append(rel)

    def set_snapshot(self, snapshot_id: int | None) -> None:
        self.data["snapshot_id"] = snapshot_id

    def route(self, asset: str, routes: list[dict[str, object]]) -> None:
        self.data.setdefault("routes", {})[asset] = routes

    def save(self) -> None:
        ensure_dir(self.catalog)
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
