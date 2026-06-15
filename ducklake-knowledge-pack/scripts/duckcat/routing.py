from __future__ import annotations

from pathlib import Path


def route_context(
    asset_name: str,
    files: list[Path],
    sql_lineage: dict[Path, dict[str, list[str]]],
    asset_columns: list[str] | None = None,
) -> list[dict[str, object]]:
    routes: list[dict[str, object]] = []
    asset_lower = asset_name.lower()
    strong_columns = {column.lower() for column in asset_columns or [] if column.lower().endswith("_id") or column.lower() in {"id", "uuid"}}
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        score = 0.0
        reason = ""
        if asset_lower in path.name.lower():
            score = 0.8
            reason = "filename match"
        elif asset_lower in text:
            score = 0.4
            reason = "weak textual mention"
        else:
            matched_columns = sorted(column for column in strong_columns if column in text)
            if len(matched_columns) >= 2 or (matched_columns and asset_lower.rstrip("s") in text):
                score = 0.6
                reason = "strong column overlap: " + ", ".join(matched_columns[:5])
        if score >= 0.4:
            routes.append({"path": path.as_posix(), "score": score, "reason": reason})
    for path, lineage in sql_lineage.items():
        names = {name.lower().split(".")[-1] for name in lineage.get("inputs", []) + lineage.get("outputs", [])}
        if asset_lower in names:
            routes.append({"path": path.as_posix(), "score": 1.0, "reason": "direct SQL lineage reference"})
    return sorted(routes, key=lambda item: (-float(item["score"]), str(item["path"])))
