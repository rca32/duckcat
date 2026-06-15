from __future__ import annotations

from pathlib import Path

from .discovery import DuckLakeMetadata
from .lineage import lineage_for_file
from .routing import route_context
from .sources import SourceInventory
from .utils import frontmatter, sha256_text


def asset_markdown(
    name: str,
    columns: list[str],
    snapshot_id: int | None,
    source_evidence: list[str],
    decision_id: str | None = None,
    relation_type: str = "table",
    table_stats: list[dict[str, object]] | None = None,
    catalog_kind: str = "ducklake",
    relation: str | None = None,
    confidence: str = "medium",
) -> str:
    schema_hash = sha256_text("\n".join(columns))
    body = frontmatter(
        {
            "id": f"main_{name}",
            "type": relation_type,
            "catalog_kind": catalog_kind,
            "schema_name": "main",
            "name": name,
            "relation": relation or f"main.{name}",
            "snapshot_id": snapshot_id,
            "schema_hash": schema_hash,
            "confidence": confidence,
            "created_by_decision": decision_id or "",
        }
    )
    body += f"# {name}\n\n"
    body += "## Purpose\nDocument the role of this asset using source evidence and build decisions.\n\n"
    if catalog_kind == "ducklake":
        body += f"## Snapshot\nDuckLake snapshot `{snapshot_id}` 기준 문서다.\n\n"
    else:
        body += "## Snapshot\nThis asset is derived from external source metadata and is not verified as a DuckLake relation.\n\n"
    if decision_id:
        body += f"## Build Decision\nThis asset is connected to `../decisions/{decision_id}.md`.\n\n"
    body += "## Schema\n"
    if columns:
        body += "\n".join(f"- `{column}`" for column in columns) + "\n\n"
    else:
        body += "- Schema metadata was not available during generation.\n\n"
    body += "## Grain\nRecord the row-level grain when it is known from source data or decisions.\n\n"
    body += f"## Files and Statistics\nSee `../files/{name}.md` for file manifests and statistics.\n"
    if table_stats:
        for row in table_stats:
            body += f"- Metadata stats: `{row}`\n"
    body += "\n"
    body += f"## Lineage\nSee `../lineage/{name}.md` for upstream and downstream references.\n\n"
    body += "## Usage Notes\nCapture caveats, joins, and metric rules here.\n\n"
    body += "## Source Evidence\n"
    body += "\n".join(f"- `{item}`" for item in source_evidence) if source_evidence else "- No routed evidence yet."
    body += "\n"
    return body


def file_manifest_markdown(
    name: str,
    files: list[dict[str, object]],
    deletes: list[dict[str, object]],
    table_stats: list[dict[str, object]] | None = None,
    column_stats: list[dict[str, object]] | None = None,
    file_column_stats: list[dict[str, object]] | None = None,
    file_variant_stats: list[dict[str, object]] | None = None,
    partitions: list[dict[str, object]] | None = None,
    partition_columns: list[dict[str, object]] | None = None,
    file_partition_values: list[dict[str, object]] | None = None,
    column_tags: list[dict[str, object]] | None = None,
) -> str:
    body = frontmatter({"id": f"files_{name}", "asset_id": f"main_{name}", "data_file_count": len(files), "delete_file_count": len(deletes)})
    body += f"# Files: {name}\n\n## Data Files\n"
    body += "\n".join(f"- `{row}`" for row in files) if files else "- No DuckLake data files discovered."
    body += "\n\n## Delete Files\n"
    body += "\n".join(f"- `{row}`" for row in deletes) if deletes else "- No DuckLake delete files discovered."
    body += "\n\n## Table Statistics\n"
    body += "\n".join(f"- `{row}`" for row in table_stats or []) if table_stats else "- No DuckLake table stats discovered."
    body += "\n\n## Column Statistics\n"
    body += "\n".join(f"- `{row}`" for row in column_stats or []) if column_stats else "- No DuckLake table column stats discovered."
    body += "\n\n## File Column Statistics\n"
    body += "\n".join(f"- `{row}`" for row in file_column_stats or []) if file_column_stats else "- No DuckLake file column stats discovered."
    body += "\n\n## File Variant Statistics\n"
    body += "\n".join(f"- `{row}`" for row in file_variant_stats or []) if file_variant_stats else "- No DuckLake file variant stats discovered."
    body += "\n\n## Partitions\n"
    partition_rows = (partitions or []) + (partition_columns or []) + (file_partition_values or [])
    body += "\n".join(f"- `{row}`" for row in partition_rows) if partition_rows else "- No DuckLake partition metadata discovered."
    body += "\n\n## Tags\n"
    body += "\n".join(f"- `{row}`" for row in column_tags or []) if column_tags else "- No DuckLake column tags discovered."
    body += "\n"
    return body


def lineage_markdown(
    name: str,
    inventory: SourceInventory,
    routes: list[dict[str, object]] | None = None,
    columns: list[str] | None = None,
) -> str:
    sql_lineage = {path: lineage_for_file(path) for path in inventory.sql}
    routes = routes if routes is not None else route_context(name, inventory.docs + inventory.repo_files, sql_lineage, asset_columns=columns)
    body = frontmatter({"id": f"lineage_{name}", "asset_id": f"main_{name}"})
    body += f"# Lineage: {name}\n\n## SQL References\n"
    found = False
    for path, lineage in sql_lineage.items():
        names = {item.lower().split(".")[-1] for item in lineage["inputs"] + lineage["outputs"]}
        if name.lower() in names:
            found = True
            body += f"- `{path}` inputs={lineage['inputs']} outputs={lineage['outputs']}\n"
    if not found:
        body += "- No direct SQL lineage references discovered.\n"
    body += "\n## Routed Context\n"
    body += "\n".join(f"- score `{route['score']}` `{route['path']}`: {route['reason']}" for route in routes) if routes else "- No routed context yet."
    body += "\n"
    return body


def query_markdown(name: str, inventory: SourceInventory) -> str:
    body = frontmatter({"id": f"queries_{name}", "asset_id": f"main_{name}"})
    body += f"# Queries: {name}\n\n"
    matches = [path for path in inventory.sql if name.lower() in path.read_text(encoding="utf-8", errors="replace").lower()]
    matches.extend(model.path for model in inventory.dbt_models if model.name == name and model.path.exists())
    body += "\n".join(f"- `{path}`" for path in matches) if matches else "- No query examples discovered."
    body += "\n"
    return body


def metadata_columns(name: str, metadata: DuckLakeMetadata) -> list[str]:
    columns: list[str] = []
    for row in metadata.columns:
        table_name = str(row.get("table_name") or row.get("table") or row.get("name") or "")
        if table_name.lower() == name.lower():
            column = row.get("column_name") or row.get("name")
            if column:
                columns.append(str(column))
    return columns
