from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .decisions import decision_id, decision_markdown
from .discovery import DuckLakeMetadata
from .lineage import lineage_for_file
from .generation import asset_markdown, file_manifest_markdown, lineage_markdown, metadata_columns, query_markdown
from .routing import route_context
from .sources import SourceInventory
from .trajectory import Trajectory
from .utils import ensure_dir, frontmatter, write_text_preserving_manual


CATALOG_DIRS = ["assets", "files", "lineage", "queries", "decisions"]


def init_catalog(catalog: Path) -> None:
    ensure_dir(catalog)
    for name in CATALOG_DIRS:
        ensure_dir(catalog / name)


def append_build_log(catalog: Path, text: str) -> None:
    init_catalog(catalog)
    path = catalog / "build-log.md"
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"\n## {timestamp}\n\n{text.rstrip()}\n")


def write_index(catalog: Path, ducklake: str | None, asset_names: list[str], trajectory: Trajectory) -> None:
    body = frontmatter({"id": "catalog_index", "ducklake": ducklake or "", "asset_count": len(asset_names)})
    body += "# DuckLake Knowledge Pack\n\n"
    body += "## Assets\n"
    body += "\n".join(f"- [`{name}`](assets/{name}.md)" for name in asset_names) if asset_names else "- No assets generated yet."
    body += "\n\n## Core Files\n- [DuckLake](ducklake.md)\n- [Snapshots](snapshots.md)\n- [Build Log](build-log.md)\n- [Trajectory](trajectory.json)\n"
    path = catalog / "index.md"
    write_text_preserving_manual(path, body)
    trajectory.generated(path)


def write_ducklake(catalog: Path, ducklake: str | None, metadata: DuckLakeMetadata, trajectory: Trajectory) -> None:
    body = frontmatter({"id": "ducklake", "ducklake": ducklake or "", "snapshot_id": metadata.snapshot_id})
    body += "# DuckLake\n\n"
    body += f"- URI: `{ducklake or 'unknown'}`\n"
    body += f"- Target snapshot: `{metadata.snapshot_id}`\n"
    body += f"- Schemas discovered: `{len(metadata.schemas)}`\n"
    body += f"- Tables discovered: `{len(metadata.tables)}`\n"
    body += f"- Views discovered: `{len(metadata.views)}`\n"
    if metadata.metadata:
        body += "\n## Metadata\n"
        body += "\n".join(f"- `{row}`" for row in metadata.metadata[:20]) + "\n"
    if metadata.snapshot_changes:
        body += "\n## Snapshot Changes\n"
        body += "\n".join(f"- `{row}`" for row in metadata.snapshot_changes[-20:]) + "\n"
    path = catalog / "ducklake.md"
    write_text_preserving_manual(path, body)
    trajectory.generated(path)


def write_snapshots(catalog: Path, metadata: DuckLakeMetadata, trajectory: Trajectory) -> None:
    body = frontmatter({"id": "snapshots", "target_snapshot_id": metadata.snapshot_id})
    body += "# Snapshots\n\n"
    body += f"- Target snapshot: `{metadata.snapshot_id}`\n"
    path = catalog / "snapshots.md"
    write_text_preserving_manual(path, body)
    trajectory.generated(path)


def write_asset_pack(catalog: Path, inventory: SourceInventory, metadata: DuckLakeMetadata, trajectory: Trajectory) -> list[str]:
    init_catalog(catalog)
    names = {asset.table_name: asset.columns for asset in inventory.raw_assets}
    relation_types = {asset.table_name: "table" for asset in inventory.raw_assets}
    catalog_kinds = {asset.table_name: "ducklake" for asset in inventory.raw_assets}
    relations = {asset.table_name: f"main.{asset.table_name}" for asset in inventory.raw_assets}
    for row in metadata.tables + metadata.views:
        name = str(row.get("table_name") or row.get("view_name") or row.get("name") or "")
        if name:
            names.setdefault(name, metadata_columns(name, metadata))
            relation_types[name] = "view" if "view_name" in row else "table"
            catalog_kinds[name] = "ducklake"
            relations[name] = f"main.{name}"
    dbt_by_name = {model.name: model for model in inventory.dbt_models}
    for model in inventory.dbt_models:
        if model.name not in names:
            names[model.name] = model.columns
            relation_types[model.name] = "model"
            catalog_kinds[model.name] = "dbt"
            relations[model.name] = model.relation_name
    sql_outputs: dict[str, Path] = {}
    sql_lineage = {sql_path: lineage_for_file(sql_path) for sql_path in inventory.sql}
    for sql_path in inventory.sql:
        for output in sql_lineage[sql_path].get("outputs", []):
            sql_outputs[output.split(".")[-1]] = sql_path
    generated_names = sorted(names)
    for name in generated_names:
        source_asset = next((asset for asset in inventory.raw_assets if asset.table_name == name), None)
        sql_source = sql_outputs.get(name)
        dbt_model = dbt_by_name.get(name)
        evidence = []
        if source_asset:
            evidence.append(source_asset.path.as_posix())
        if sql_source:
            evidence.append(sql_source.as_posix())
        if dbt_model:
            evidence.append(dbt_model.path.as_posix())
        operation = "create_view" if relation_types.get(name) in {"view", "model"} else "create_table"
        did = decision_id(operation, name) if source_asset or sql_source or (dbt_model and catalog_kinds.get(name) == "ducklake") else None
        columns = names.get(name) or []
        files = [row for row in metadata.data_files if name.lower() in str(row).lower()]
        deletes = [row for row in metadata.delete_files if name.lower() in str(row).lower()]
        table_stats = [row for row in metadata.table_stats if str(row.get("table_name", "")).lower() == name.lower()]
        column_stats = [row for row in metadata.table_column_stats if str(row.get("table_name", "")).lower() == name.lower()]
        file_column_stats = [row for row in metadata.file_column_stats if str(row.get("table_name", "")).lower() == name.lower()]
        file_variant_stats = [row for row in metadata.file_variant_stats if str(row.get("table_name", "")).lower() == name.lower()]
        partitions = [row for row in metadata.partition_info if str(row.get("table_name", "")).lower() == name.lower()]
        partition_columns = [row for row in metadata.partition_columns if str(row.get("table_name", "")).lower() == name.lower()]
        file_partition_values = [row for row in metadata.file_partition_values if str(row.get("table_name", "")).lower() == name.lower()]
        column_tags = [row for row in metadata.column_tags if str(row.get("table_name", "")).lower() == name.lower()]
        asset_path = catalog / "assets" / f"{name}.md"
        catalog_kind = catalog_kinds.get(name, "ducklake")
        asset_snapshot = metadata.snapshot_id if catalog_kind == "ducklake" else None
        write_text_preserving_manual(
            asset_path,
            asset_markdown(
                name,
                columns,
                asset_snapshot,
                evidence,
                did,
                relation_type=relation_types.get(name, "table"),
                table_stats=table_stats,
                catalog_kind=catalog_kind,
                relation=relations.get(name),
                confidence="high" if catalog_kind == "ducklake" else "medium",
            ),
        )
        trajectory.generated(asset_path)
        files_path = catalog / "files" / f"{name}.md"
        write_text_preserving_manual(
            files_path,
            file_manifest_markdown(
                name,
                files,
                deletes,
                table_stats=table_stats,
                column_stats=column_stats,
                file_column_stats=file_column_stats,
                file_variant_stats=file_variant_stats,
                partitions=partitions,
                partition_columns=partition_columns,
                file_partition_values=file_partition_values,
                column_tags=column_tags,
            ),
        )
        trajectory.generated(files_path)
        lineage_path = catalog / "lineage" / f"{name}.md"
        routes = route_context(name, inventory.docs + inventory.repo_files, sql_lineage, asset_columns=columns)
        trajectory.route(name, routes)
        write_text_preserving_manual(lineage_path, lineage_markdown(name, inventory, routes=routes, columns=columns))
        trajectory.generated(lineage_path)
        query_path = catalog / "queries" / f"{name}.md"
        write_text_preserving_manual(query_path, query_markdown(name, inventory))
        trajectory.generated(query_path)
        if source_asset:
            sql = f"CREATE TABLE {name} AS FROM '{source_asset.path.as_posix()}';"
            decision_path = catalog / "decisions" / f"{did}.md"
            write_text_preserving_manual(decision_path, decision_markdown("create_table", name, sql, metadata.snapshot_id, [source_asset.path]))
            trajectory.generated(decision_path)
        elif sql_source:
            sql = sql_source.read_text(encoding="utf-8", errors="replace")
            decision_path = catalog / "decisions" / f"{did}.md"
            write_text_preserving_manual(decision_path, decision_markdown(operation, name, sql, metadata.snapshot_id, [sql_source]))
            trajectory.generated(decision_path)
        elif dbt_model and catalog_kinds.get(name) == "ducklake":
            sql = dbt_model.path.read_text(encoding="utf-8", errors="replace") if dbt_model.path.exists() else ""
            decision_path = catalog / "decisions" / f"{did}.md"
            write_text_preserving_manual(decision_path, decision_markdown(operation, name, sql, metadata.snapshot_id, [dbt_model.path]))
            trajectory.generated(decision_path)
    return generated_names
