from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .discovery import DuckLakeMetadata, discover_ducklake
from .generation import metadata_columns
from .utils import sha256_text


@dataclass
class EvalResult:
    ok: bool
    checks: list[dict[str, str]]

    def add(self, name: str, status: str, detail: str) -> None:
        self.checks.append({"name": name, "status": status, "detail": detail})
        if status == "fail":
            self.ok = False


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    data: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip().strip('"')
    return data


def _section_names(text: str) -> set[str]:
    return {
        line.lstrip("#").strip()
        for line in text.splitlines()
        if line.startswith("## ")
    }


def _list_schema_columns(text: str) -> list[str]:
    lines = text.splitlines()
    columns: list[str] = []
    in_schema = False
    for line in lines:
        if line.startswith("## "):
            in_schema = line.strip() == "## Schema"
            continue
        if in_schema and line.startswith("- `") and "`" in line[3:]:
            columns.append(line.split("`", 2)[1])
    return columns


def _parse_int(value: str) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _target_snapshot(catalog: Path, trajectory: dict[str, object]) -> int | None:
    value = trajectory.get("snapshot_id")
    if value is not None:
        return _parse_int(str(value))
    snapshots_path = catalog / "snapshots.md"
    if snapshots_path.exists():
        fm = _frontmatter(snapshots_path.read_text(encoding="utf-8", errors="replace"))
        return _parse_int(fm.get("target_snapshot_id", ""))
    return None


def _rows_for_asset(rows: list[dict[str, object]], name: str) -> list[dict[str, object]]:
    return [row for row in rows if str(row.get("table_name", "")).lower() == name.lower()]


def _live_asset_names(metadata: DuckLakeMetadata) -> set[str]:
    names = set()
    for row in metadata.tables:
        name = row.get("table_name") or row.get("name")
        if name:
            names.add(str(name))
    for row in metadata.views:
        name = row.get("view_name") or row.get("name")
        if name:
            names.add(str(name))
    return names


def evaluate_catalog(
    catalog: Path,
    ducklake: str | None = None,
    snapshot_version: int | None = None,
    snapshot_time: str | None = None,
) -> EvalResult:
    result = EvalResult(ok=True, checks=[])
    required = ["index.md", "ducklake.md", "snapshots.md", "build-log.md", "trajectory.json"]
    for rel in required:
        path = catalog / rel
        result.add(f"required:{rel}", "pass" if path.exists() else "fail", "exists" if path.exists() else "missing")
    trajectory_path = catalog / "trajectory.json"
    trajectory = {}
    if trajectory_path.exists():
        try:
            trajectory = json.loads(trajectory_path.read_text(encoding="utf-8"))
            result.add("trajectory:json", "pass", "valid JSON")
        except json.JSONDecodeError as exc:
            result.add("trajectory:json", "fail", str(exc))
    if trajectory:
        result.add("trajectory:executed_sql", "pass" if "executed_sql" in trajectory else "fail", "executed_sql key checked")
        result.add("trajectory:generated_files", "pass" if trajectory.get("generated_files") else "fail", "generated files recorded")
        result.add("trajectory:routes", "pass" if "routes" in trajectory else "warn", "route map checked")
    live_metadata = DuckLakeMetadata()
    if ducklake:
        live_metadata = discover_ducklake(ducklake, snapshot_version=snapshot_version, snapshot_time=snapshot_time)
        if live_metadata.snapshot_id is None and not live_metadata.tables and not live_metadata.views:
            result.add("live-ducklake", "warn", "DuckLake metadata unavailable")
        else:
            result.add("live-ducklake", "pass", f"snapshot={live_metadata.snapshot_id}")
    assets = sorted((catalog / "assets").glob("*.md")) if (catalog / "assets").exists() else []
    decisions = sorted((catalog / "decisions").glob("*.md")) if (catalog / "decisions").exists() else []
    file_docs = sorted((catalog / "files").glob("*.md")) if (catalog / "files").exists() else []
    lineage_docs = sorted((catalog / "lineage").glob("*.md")) if (catalog / "lineage").exists() else []
    result.add("assets:present", "pass" if assets else "warn", f"{len(assets)} asset docs")
    required_asset_sections = {
        "Purpose",
        "Snapshot",
        "Schema",
        "Grain",
        "Files and Statistics",
        "Lineage",
        "Usage Notes",
        "Source Evidence",
    }
    target_snapshot = _target_snapshot(catalog, trajectory)
    asset_kinds: dict[str, str] = {}
    for asset in assets:
        text = asset.read_text(encoding="utf-8", errors="replace")
        fm = _frontmatter(text)
        catalog_kind = fm.get("catalog_kind", "ducklake")
        asset_kinds[asset.stem] = catalog_kind
        result.add(f"frontmatter:{asset.name}", "pass" if fm else "fail", "frontmatter present" if fm else "frontmatter missing")
        sections = _section_names(text)
        missing = sorted(required_asset_sections - sections)
        result.add(f"asset-sections:{asset.name}", "pass" if not missing else "fail", "all required sections" if not missing else ", ".join(missing))
        asset_snapshot = _parse_int(fm.get("snapshot_id", ""))
        if target_snapshot is not None and asset_snapshot is not None:
            result.add(
                f"snapshot:{asset.name}",
                "pass" if asset_snapshot == target_snapshot else "fail",
                f"asset={asset_snapshot} target={target_snapshot}",
            )
        columns = _list_schema_columns(text)
        schema_hash = fm.get("schema_hash", "")
        if columns and schema_hash:
            expected_hash = sha256_text("\n".join(columns))
            result.add(f"schema-hash:{asset.name}", "pass" if schema_hash == expected_hash else "fail", schema_hash)
        else:
            result.add(f"schema-hash:{asset.name}", "warn", "schema columns or hash unavailable")
        if ducklake and catalog_kind == "ducklake" and (live_metadata.tables or live_metadata.views):
            live_names = _live_asset_names(live_metadata)
            result.add(f"live-asset:{asset.name}", "pass" if asset.stem in live_names else "fail", asset.stem)
            live_columns = metadata_columns(asset.stem, live_metadata)
            if live_columns:
                result.add(
                    f"live-schema:{asset.name}",
                    "pass" if columns == live_columns else "fail",
                    f"catalog={columns} live={live_columns}",
                )
            else:
                result.add(f"live-schema:{asset.name}", "warn", "live columns unavailable")
        elif ducklake and catalog_kind != "ducklake":
            result.add(f"live-asset:{asset.name}", "pass", f"skipped non-DuckLake asset kind={catalog_kind}")
        decision = fm.get("created_by_decision", "")
        if decision:
            expected = catalog / "decisions" / f"{decision}.md"
            result.add(f"decision-link:{asset.name}", "pass" if expected.exists() else "fail", expected.as_posix())
        else:
            result.add(f"decision-link:{asset.name}", "warn", "no created_by_decision")
        expected_files = catalog / "files" / asset.name
        expected_lineage = catalog / "lineage" / asset.name
        expected_queries = catalog / "queries" / asset.name
        result.add(f"asset-file-doc:{asset.name}", "pass" if expected_files.exists() else "fail", expected_files.as_posix())
        result.add(f"asset-lineage-doc:{asset.name}", "pass" if expected_lineage.exists() else "fail", expected_lineage.as_posix())
        result.add(f"asset-query-doc:{asset.name}", "pass" if expected_queries.exists() else "fail", expected_queries.as_posix())
        routes = trajectory.get("routes", {}).get(asset.stem, []) if isinstance(trajectory.get("routes"), dict) else []
        result.add(f"route:{asset.name}", "pass" if routes else "warn", f"{len(routes)} routed context entries")
    for decision in decisions:
        fm = _frontmatter(decision.read_text(encoding="utf-8", errors="replace"))
        asset_id = fm.get("asset_id", "")
        result.add(f"decision-frontmatter:{decision.name}", "pass" if asset_id else "fail", "asset_id present" if asset_id else "asset_id missing")
        asset_name = asset_id.removeprefix("main_")
        if asset_name:
            result.add(
                f"decision-asset:{decision.name}",
                "pass" if (catalog / "assets" / f"{asset_name}.md").exists() else "fail",
                asset_name,
            )
    for file_doc in file_docs:
        text = file_doc.read_text(encoding="utf-8", errors="replace")
        fm = _frontmatter(text)
        listed_data = len(re.findall(r"^- `\\{", text, flags=re.MULTILINE))
        declared_data = _parse_int(fm.get("data_file_count", ""))
        if declared_data is not None:
            status = "pass" if declared_data == 0 or listed_data >= declared_data else "fail"
            result.add(f"file-count:{file_doc.name}", status, f"declared={declared_data} listed={listed_data}")
        if ducklake and asset_kinds.get(file_doc.stem, "ducklake") == "ducklake" and (live_metadata.tables or live_metadata.views):
            live_data = len(_rows_for_asset(live_metadata.data_files, file_doc.stem))
            live_deletes = len(_rows_for_asset(live_metadata.delete_files, file_doc.stem))
            declared_deletes = _parse_int(fm.get("delete_file_count", ""))
            if declared_data is not None:
                result.add(
                    f"live-data-files:{file_doc.name}",
                    "pass" if declared_data == live_data else "fail",
                    f"catalog={declared_data} live={live_data}",
                )
            if declared_deletes is not None:
                result.add(
                    f"live-delete-files:{file_doc.name}",
                    "pass" if declared_deletes == live_deletes else "fail",
                    f"catalog={declared_deletes} live={live_deletes}",
                )
    known_assets = {path.stem for path in assets}
    external_patterns = ("`/", "`.", "://")
    for lineage_doc in lineage_docs:
        text = lineage_doc.read_text(encoding="utf-8", errors="replace")
        references = set(re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", text))
        unknown = sorted(ref for ref in references if ref not in known_assets and not any(pattern in ref for pattern in external_patterns))
        # Most generated lineage text contains headings or labels in backticks only for known assets.
        result.add(f"lineage-reference:{lineage_doc.name}", "pass" if not unknown else "warn", "known assets or external refs" if not unknown else ", ".join(unknown[:10]))
    link_pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    for md in catalog.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="replace")
        for link in link_pattern.findall(text):
            if "://" in link or link.startswith("#"):
                continue
            target = (md.parent / link.split("#", 1)[0]).resolve()
            result.add(f"link:{md.relative_to(catalog)}", "pass" if target.exists() else "fail", link)
    return result


def format_eval(result: EvalResult) -> str:
    lines = ["PASS" if result.ok else "FAIL"]
    for check in result.checks:
        lines.append(f"- {check['status'].upper()} {check['name']}: {check['detail']}")
    return "\n".join(lines)
