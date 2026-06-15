from __future__ import annotations

from dataclasses import dataclass, field

from ..duckdb_cli import DuckDBRunner


@dataclass
class DuckLakeMetadata:
    metadata: list[dict[str, object]] = field(default_factory=list)
    snapshot_id: int | None = None
    schemas: list[dict[str, object]] = field(default_factory=list)
    tables: list[dict[str, object]] = field(default_factory=list)
    views: list[dict[str, object]] = field(default_factory=list)
    columns: list[dict[str, object]] = field(default_factory=list)
    data_files: list[dict[str, object]] = field(default_factory=list)
    delete_files: list[dict[str, object]] = field(default_factory=list)
    table_stats: list[dict[str, object]] = field(default_factory=list)
    table_column_stats: list[dict[str, object]] = field(default_factory=list)
    file_column_stats: list[dict[str, object]] = field(default_factory=list)
    file_variant_stats: list[dict[str, object]] = field(default_factory=list)
    partition_info: list[dict[str, object]] = field(default_factory=list)
    partition_columns: list[dict[str, object]] = field(default_factory=list)
    file_partition_values: list[dict[str, object]] = field(default_factory=list)
    tags: list[dict[str, object]] = field(default_factory=list)
    column_tags: list[dict[str, object]] = field(default_factory=list)
    snapshot_changes: list[dict[str, object]] = field(default_factory=list)
    sort_info: list[dict[str, object]] = field(default_factory=list)
    sort_expressions: list[dict[str, object]] = field(default_factory=list)


def _try_query(runner: DuckDBRunner, sql: str) -> list[dict[str, object]]:
    try:
        return runner.query(sql)
    except Exception:
        return []


def _metadata_table(name: str) -> str:
    return f"__ducklake_metadata_lake.main.{name}"


def _visibility(snapshot_id: int | None, alias: str = "") -> str:
    if snapshot_id is None:
        return ""
    prefix = f"{alias}." if alias else ""
    return (
        f" WHERE {snapshot_id} >= {prefix}begin_snapshot "
        f"AND ({snapshot_id} < {prefix}end_snapshot OR {prefix}end_snapshot IS NULL)"
    )


def _sql_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def discover_ducklake(
    ducklake: str,
    snapshot_version: int | None = None,
    snapshot_time: str | None = None,
) -> DuckLakeMetadata:
    runner = DuckDBRunner(ducklake)
    metadata = DuckLakeMetadata(snapshot_id=snapshot_version)
    if not runner.available():
        return metadata
    if metadata.snapshot_id is None and snapshot_time:
        rows = _try_query(
            runner,
            "SELECT max(snapshot_id) AS snapshot_id "
            f"FROM {_metadata_table('ducklake_snapshot')} "
            f"WHERE snapshot_time <= CAST({_sql_string(snapshot_time)} AS TIMESTAMPTZ)",
        )
        if rows and rows[0].get("snapshot_id") is not None:
            metadata.snapshot_id = int(rows[0]["snapshot_id"])
    if metadata.snapshot_id is None:
        rows = _try_query(runner, f"SELECT max(snapshot_id) AS snapshot_id FROM {_metadata_table('ducklake_snapshot')}")
        if rows and rows[0].get("snapshot_id") is not None:
            metadata.snapshot_id = int(rows[0]["snapshot_id"])
    metadata.metadata = _try_query(runner, f"SELECT * FROM {_metadata_table('ducklake_metadata')}")
    metadata.snapshot_changes = _try_query(
        runner,
        f"SELECT * FROM {_metadata_table('ducklake_snapshot_changes')}"
        + (f" WHERE snapshot_id <= {metadata.snapshot_id}" if metadata.snapshot_id is not None else ""),
    )
    metadata.schemas = _try_query(runner, f"SELECT * FROM {_metadata_table('ducklake_schema')}" + _visibility(metadata.snapshot_id))
    metadata.tables = _try_query(runner, f"SELECT * FROM {_metadata_table('ducklake_table')}" + _visibility(metadata.snapshot_id))
    metadata.views = _try_query(runner, f"SELECT * FROM {_metadata_table('ducklake_view')}" + _visibility(metadata.snapshot_id))
    metadata.columns = _try_query(
        runner,
        "SELECT c.*, t.table_name "
        f"FROM {_metadata_table('ducklake_column')} c "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON c.table_id = t.table_id"
        + _visibility(metadata.snapshot_id, "c"),
    )
    live_columns = _try_query(
        runner,
        "SELECT table_name, column_name, data_type AS column_type "
        "FROM information_schema.columns "
        "WHERE table_catalog = 'lake' AND table_schema = 'main' "
        "ORDER BY table_name, ordinal_position",
    )
    seen_columns = {
        (str(row.get("table_name")), str(row.get("column_name")))
        for row in metadata.columns
    }
    for row in live_columns:
        key = (str(row.get("table_name")), str(row.get("column_name")))
        if key not in seen_columns:
            metadata.columns.append(row)
    metadata.data_files = _try_query(
        runner,
        "SELECT f.*, t.table_name "
        f"FROM {_metadata_table('ducklake_data_file')} f "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON f.table_id = t.table_id"
        + _visibility(metadata.snapshot_id, "f"),
    )
    metadata.delete_files = _try_query(
        runner,
        "SELECT f.*, t.table_name "
        f"FROM {_metadata_table('ducklake_delete_file')} f "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON f.table_id = t.table_id"
        + _visibility(metadata.snapshot_id, "f"),
    )
    metadata.table_stats = _try_query(
        runner,
        "SELECT s.*, t.table_name "
        f"FROM {_metadata_table('ducklake_table_stats')} s "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON s.table_id = t.table_id",
    )
    metadata.table_column_stats = _try_query(
        runner,
        "SELECT s.*, t.table_name, c.column_name "
        f"FROM {_metadata_table('ducklake_table_column_stats')} s "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON s.table_id = t.table_id "
        f"LEFT JOIN {_metadata_table('ducklake_column')} c ON s.table_id = c.table_id AND s.column_id = c.column_id",
    )
    metadata.file_column_stats = _try_query(
        runner,
        "SELECT s.*, t.table_name, c.column_name "
        f"FROM {_metadata_table('ducklake_file_column_stats')} s "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON s.table_id = t.table_id "
        f"LEFT JOIN {_metadata_table('ducklake_column')} c ON s.table_id = c.table_id AND s.column_id = c.column_id",
    )
    metadata.file_variant_stats = _try_query(
        runner,
        "SELECT s.*, t.table_name, c.column_name "
        f"FROM {_metadata_table('ducklake_file_variant_stats')} s "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON s.table_id = t.table_id "
        f"LEFT JOIN {_metadata_table('ducklake_column')} c ON s.table_id = c.table_id AND s.column_id = c.column_id",
    )
    metadata.partition_info = _try_query(
        runner,
        "SELECT p.*, t.table_name "
        f"FROM {_metadata_table('ducklake_partition_info')} p "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON p.table_id = t.table_id"
        + _visibility(metadata.snapshot_id, "p"),
    )
    metadata.partition_columns = _try_query(
        runner,
        "SELECT p.*, t.table_name, c.column_name "
        f"FROM {_metadata_table('ducklake_partition_column')} p "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON p.table_id = t.table_id "
        f"LEFT JOIN {_metadata_table('ducklake_column')} c ON p.table_id = c.table_id AND p.column_id = c.column_id",
    )
    metadata.file_partition_values = _try_query(
        runner,
        "SELECT p.*, t.table_name "
        f"FROM {_metadata_table('ducklake_file_partition_value')} p "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON p.table_id = t.table_id",
    )
    metadata.tags = _try_query(runner, f"SELECT * FROM {_metadata_table('ducklake_tag')}" + _visibility(metadata.snapshot_id))
    metadata.column_tags = _try_query(
        runner,
        "SELECT tag.*, t.table_name, c.column_name "
        f"FROM {_metadata_table('ducklake_column_tag')} tag "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON tag.table_id = t.table_id "
        f"LEFT JOIN {_metadata_table('ducklake_column')} c ON tag.table_id = c.table_id AND tag.column_id = c.column_id"
        + _visibility(metadata.snapshot_id, "tag"),
    )
    metadata.sort_info = _try_query(
        runner,
        "SELECT s.*, t.table_name "
        f"FROM {_metadata_table('ducklake_sort_info')} s "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON s.table_id = t.table_id"
        + _visibility(metadata.snapshot_id, "s"),
    )
    metadata.sort_expressions = _try_query(
        runner,
        "SELECT e.*, t.table_name "
        f"FROM {_metadata_table('ducklake_sort_expression')} e "
        f"LEFT JOIN {_metadata_table('ducklake_table')} t ON e.table_id = t.table_id",
    )
    return metadata
