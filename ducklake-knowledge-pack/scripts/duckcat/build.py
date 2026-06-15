from __future__ import annotations

from pathlib import Path

from .discovery import DuckLakeMetadata, discover_ducklake
from .duckdb_cli import DuckDBRunner, quote_ident, quote_path
from .eval import evaluate_catalog, format_eval
from .lineage import extract_sql_lineage, lineage_for_file
from .pack import append_build_log, init_catalog, write_asset_pack, write_ducklake, write_index, write_snapshots
from .sources import inspect_sources
from .trajectory import Trajectory
from .utils import ensure_dir, write_text_preserving_manual


DESTRUCTIVE_SQL = ("drop ", "create or replace", "delete from", "update ", "truncate ", "alter table")


def _columns_by_asset(inventory) -> dict[str, list[str]]:
    columns = {asset.table_name: asset.columns for asset in inventory.raw_assets}
    for model in inventory.dbt_models:
        columns.setdefault(model.name, model.columns)
    return columns


def _grain_candidates(columns: list[str]) -> list[str]:
    exact = [column for column in columns if column.lower() in {"id", "uuid"} or column.lower().endswith("_id")]
    return exact[:5]


def _partition_candidates(columns: list[str]) -> list[str]:
    markers = ("date", "time", "created_at", "updated_at", "month", "year")
    return [column for column in columns if any(marker in column.lower() for marker in markers)][:5]


def _join_candidates(columns_by_asset: dict[str, list[str]]) -> list[str]:
    joins: list[str] = []
    names = sorted(columns_by_asset)
    for index, left in enumerate(names):
        for right in names[index + 1 :]:
            shared = sorted(
                column
                for column in set(columns_by_asset[left]) & set(columns_by_asset[right])
                if column.lower().endswith("_id") or column.lower() == "id"
            )
            if shared:
                joins.append(f"`{left}` <-> `{right}` on {', '.join(f'`{column}`' for column in shared[:5])}")
    return joins


def _risk_lines(sql_paths: list[Path]) -> list[str]:
    risks: list[str] = []
    for path in sql_paths:
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        for keyword in DESTRUCTIVE_SQL:
            if keyword in text:
                risks.append(f"- `{path}` contains `{keyword.strip()}` and needs explicit user confirmation before mutation.")
    return risks


def _is_create_statement(sql: str) -> bool:
    return sql.lstrip().lower().startswith(("create table", "create or replace table", "create view", "create or replace view"))


def _dbt_materialization_sql(model_name: str, sql: str) -> str:
    if _is_create_statement(sql):
        return sql
    return f"CREATE VIEW IF NOT EXISTS {quote_ident(model_name)} AS\n{sql.rstrip().rstrip(';')};"


def _ambiguities(columns_by_asset: dict[str, list[str]], inventory) -> list[str]:
    ambiguities: list[str] = []
    names: dict[str, list[str]] = {}
    for asset in inventory.raw_assets:
        names.setdefault(asset.table_name, []).append(asset.path.as_posix())
    for model in inventory.dbt_models:
        names.setdefault(model.name, []).append(model.path.as_posix())
    for name, paths in sorted(names.items()):
        if len(paths) > 1:
            ambiguities.append(f"- `{name}` has multiple source candidates: {', '.join(f'`{path}`' for path in paths)}")
    for name, columns in sorted(columns_by_asset.items()):
        if not columns:
            ambiguities.append(f"- `{name}` has no discovered columns; grain and joins are uncertain.")
        elif not _grain_candidates(columns):
            ambiguities.append(f"- `{name}` has no obvious id column; grain needs human review.")
    return ambiguities


def plan(
    raw: list[Path],
    docs: list[Path],
    sql: list[Path],
    out: Path,
    repo: Path | None = None,
    dbt: list[Path] | None = None,
) -> None:
    inventory = inspect_sources(raw=raw, docs=docs, sql=sql, dbt=dbt, repo=repo)
    ensure_dir(out.parent)
    lines = ["# DuckLake Build Plan", "", "## Raw Assets"]
    for asset in inventory.raw_assets:
        lines.append(f"- `{asset.path}` -> table `{asset.table_name}` columns={asset.columns or 'unknown'}")
    if not inventory.raw_assets:
        lines.append("- No raw assets discovered.")
    lines.extend(["", "## dbt Models"])
    for model in inventory.dbt_models:
        deps = ", ".join(f"`{dep}`" for dep in model.depends_on) or "none"
        lines.append(f"- `{model.name}` relation `{model.relation_name}` columns={model.columns or 'unknown'} depends_on={deps}")
    if not inventory.dbt_models:
        lines.append("- No dbt models discovered.")
    lines.extend(["", "## SQL Models"])
    for path in inventory.sql:
        lineage = lineage_for_file(path)
        lines.append(f"- `{path}` inputs={lineage['inputs']} outputs={lineage['outputs']}")
    if not inventory.sql:
        lines.append("- No SQL model files discovered.")
    lines.extend(["", "## Docs", *[f"- `{path}`" for path in inventory.docs]])
    columns_by_asset = _columns_by_asset(inventory)
    lines.extend(["", "## Grain Candidates"])
    for name, columns in sorted(columns_by_asset.items()):
        grains = _grain_candidates(columns)
        lines.append(f"- `{name}`: {', '.join(f'`{column}`' for column in grains) if grains else 'needs review'}")
    lines.extend(["", "## Join Candidates"])
    joins = _join_candidates(columns_by_asset)
    lines.extend(f"- {join}" for join in joins)
    if not joins:
        lines.append("- No deterministic join candidates discovered.")
    lines.extend(["", "## Partition Candidates"])
    for name, columns in sorted(columns_by_asset.items()):
        partitions = _partition_candidates(columns)
        lines.append(f"- `{name}`: {', '.join(f'`{column}`' for column in partitions) if partitions else 'none'}")
    lines.extend(["", "## Risks and Ambiguities"])
    risks = _risk_lines(inventory.sql)
    ambiguities = _ambiguities(columns_by_asset, inventory)
    lines.extend(risks or [])
    lines.extend(ambiguities or [])
    if not risks and not ambiguities:
        lines.append("- No deterministic risks or ambiguities found.")
    lines.extend(["", "## SQL Draft"])
    for asset in inventory.raw_assets:
        lines.append("```sql")
        lines.append(f"CREATE TABLE {asset.table_name} AS FROM '{asset.path.as_posix()}';")
        lines.append("```")
    for model in inventory.dbt_models:
        if model.path.exists() and model.path.suffix == ".sql":
            lineage = extract_sql_lineage(model.path.read_text(encoding="utf-8", errors="replace"))
            lines.append("```sql")
            lines.append(f"-- dbt model {model.name}; lineage inputs={lineage['inputs']} outputs={lineage['outputs']}")
            lines.append(model.path.read_text(encoding="utf-8", errors="replace").strip())
            lines.append("```")
    write_text_preserving_manual(out, "\n".join(lines))


def create_lake(
    ducklake: str,
    data_path: Path | None,
    out: Path,
    snapshot_version: int | None = None,
    snapshot_time: str | None = None,
) -> None:
    init_catalog(out)
    trajectory = Trajectory(out)
    sql = "INSTALL ducklake;\n"
    if data_path:
        ensure_dir(data_path)
    attach = f"ATTACH '{ducklake}' AS lake"
    if data_path:
        attach += f" (DATA_PATH '{data_path.as_posix().replace("'", "''")}')"
    attach += ";"
    runner = DuckDBRunner(None)
    try:
        runner.execute(sql + attach)
        trajectory.sql(sql + attach, "applied")
        append_build_log(out, f"Created/attached DuckLake `{ducklake}`.\n\n```sql\n{sql}{attach}\n```")
    except Exception as exc:
        trajectory.sql(sql + attach, "failed", error=str(exc))
        append_build_log(out, f"Failed to create/attach DuckLake `{ducklake}`: `{exc}`")
        trajectory.save()
        raise
    metadata = discover_ducklake(ducklake, snapshot_version=snapshot_version, snapshot_time=snapshot_time)
    trajectory.set_snapshot(metadata.snapshot_id)
    write_ducklake(out, ducklake, metadata, trajectory)
    write_snapshots(out, metadata, trajectory)
    write_index(out, ducklake, [], trajectory)
    trajectory.save()


def ingest(
    ducklake: str,
    raw: list[Path],
    out: Path,
    snapshot_version: int | None = None,
    snapshot_time: str | None = None,
) -> None:
    init_catalog(out)
    inventory = inspect_sources(raw=raw)
    runner = DuckDBRunner(ducklake)
    trajectory = Trajectory(out)
    for asset in inventory.raw_assets:
        sql = f"CREATE TABLE IF NOT EXISTS {quote_ident(asset.table_name)} AS FROM '{quote_path(asset.path)}';"
        try:
            runner.execute(sql)
            trajectory.sql(sql, "applied", asset=asset.table_name)
            append_build_log(out, f"Ingested `{asset.path}` as `{asset.table_name}`.\n\n```sql\n{sql}\n```")
        except Exception as exc:
            trajectory.sql(sql, "failed", asset=asset.table_name, error=str(exc))
            append_build_log(out, f"Failed ingest for `{asset.path}`: `{exc}`\n\n```sql\n{sql}\n```")
            trajectory.save()
            raise
    metadata = discover_ducklake(ducklake, snapshot_version=snapshot_version, snapshot_time=snapshot_time)
    trajectory.set_snapshot(metadata.snapshot_id)
    names = write_asset_pack(out, inventory, metadata, trajectory)
    write_ducklake(out, ducklake, metadata, trajectory)
    write_snapshots(out, metadata, trajectory)
    write_index(out, ducklake, names, trajectory)
    trajectory.save()


def model(
    ducklake: str,
    sql_files: list[Path],
    out: Path,
    dbt: list[Path] | None = None,
    materialize_dbt: bool = False,
    snapshot_version: int | None = None,
    snapshot_time: str | None = None,
) -> None:
    init_catalog(out)
    runner = DuckDBRunner(ducklake)
    trajectory = Trajectory(out)
    inventory = inspect_sources(sql=sql_files, dbt=dbt)
    for path in inventory.sql:
        sql = path.read_text(encoding="utf-8", errors="replace").strip()
        if not sql:
            continue
        try:
            runner.execute(sql)
            trajectory.sql(sql, "applied", source=path.as_posix(), lineage=lineage_for_file(path))
            append_build_log(out, f"Applied model SQL `{path}`.\n\n```sql\n{sql}\n```")
        except Exception as exc:
            trajectory.sql(sql, "failed", source=path.as_posix(), error=str(exc))
            append_build_log(out, f"Failed model SQL `{path}`: `{exc}`\n\n```sql\n{sql}\n```")
            trajectory.save()
            raise
    if materialize_dbt:
        for dbt_model in inventory.dbt_models:
            if not dbt_model.path.exists():
                trajectory.event("dbt_model", model=dbt_model.name, status="skipped", reason="sql file missing", path=dbt_model.path.as_posix())
                continue
            sql = _dbt_materialization_sql(
                dbt_model.name,
                dbt_model.path.read_text(encoding="utf-8", errors="replace").strip(),
            )
            if not sql.strip():
                continue
            try:
                runner.execute(sql)
                trajectory.sql(sql, "applied", source=dbt_model.path.as_posix(), dbt_model=dbt_model.name, lineage=extract_sql_lineage(sql))
                append_build_log(out, f"Materialized dbt model `{dbt_model.name}` from `{dbt_model.path}`.\n\n```sql\n{sql}\n```")
            except Exception as exc:
                trajectory.sql(sql, "failed", source=dbt_model.path.as_posix(), dbt_model=dbt_model.name, error=str(exc))
                append_build_log(out, f"Failed dbt model `{dbt_model.name}` from `{dbt_model.path}`: `{exc}`\n\n```sql\n{sql}\n```")
                trajectory.save()
                raise
    metadata = discover_ducklake(ducklake, snapshot_version=snapshot_version, snapshot_time=snapshot_time)
    names = write_asset_pack(out, inventory, metadata, trajectory)
    write_ducklake(out, ducklake, metadata, trajectory)
    write_snapshots(out, metadata, trajectory)
    write_index(out, ducklake, names, trajectory)
    trajectory.save()


def enrich(
    ducklake: str | None,
    docs: list[Path],
    sql: list[Path],
    repo: Path | None,
    out: Path,
    raw: list[Path] | None = None,
    dbt: list[Path] | None = None,
    snapshot_version: int | None = None,
    snapshot_time: str | None = None,
) -> None:
    init_catalog(out)
    trajectory = Trajectory(out)
    metadata = discover_ducklake(ducklake, snapshot_version=snapshot_version, snapshot_time=snapshot_time) if ducklake else DuckLakeMetadata()
    inventory = inspect_sources(raw=raw or [], docs=docs, sql=sql, dbt=dbt, repo=repo)
    names = write_asset_pack(out, inventory, metadata, trajectory)
    write_ducklake(out, ducklake, metadata, trajectory)
    write_snapshots(out, metadata, trajectory)
    write_index(out, ducklake, names, trajectory)
    append_build_log(out, f"Enriched catalog with `{len(names)}` assets.")
    trajectory.event("enrich", asset_count=len(names))
    trajectory.set_snapshot(metadata.snapshot_id)
    trajectory.save()


def build(
    ducklake: str,
    raw: list[Path],
    docs: list[Path],
    sql: list[Path],
    repo: Path | None,
    out: Path,
    data_path: Path | None = None,
    snapshot_version: int | None = None,
    snapshot_time: str | None = None,
    dbt: list[Path] | None = None,
    materialize_dbt: bool = False,
) -> str:
    init_catalog(out)
    trajectory = Trajectory(out)
    try:
        trajectory.event("build_step", step="plan", status="started")
        trajectory.save()
        plan(raw, docs, sql, out / "build-plan.md", repo=repo, dbt=dbt)
        trajectory.event("build_step", step="plan", status="completed")
        trajectory.save()
        trajectory.event("build_step", step="create-lake", status="started")
        trajectory.save()
        create_lake(ducklake, data_path, out, snapshot_version=snapshot_version, snapshot_time=snapshot_time)
        trajectory = Trajectory(out)
        trajectory.event("build_step", step="create-lake", status="completed")
        trajectory.save()
        if raw:
            trajectory.event("build_step", step="ingest", status="started")
            trajectory.save()
            ingest(ducklake, raw, out, snapshot_version=snapshot_version, snapshot_time=snapshot_time)
            trajectory = Trajectory(out)
            trajectory.event("build_step", step="ingest", status="completed")
            trajectory.save()
        if sql or (materialize_dbt and dbt):
            trajectory.event("build_step", step="model", status="started")
            trajectory.save()
            model(
                ducklake,
                sql,
                out,
                dbt=dbt,
                materialize_dbt=materialize_dbt,
                snapshot_version=snapshot_version,
                snapshot_time=snapshot_time,
            )
            trajectory = Trajectory(out)
            trajectory.event("build_step", step="model", status="completed")
            trajectory.save()
        trajectory.event("build_step", step="enrich", status="started")
        trajectory.save()
        enrich(ducklake, docs, sql, repo, out, raw=raw, dbt=dbt, snapshot_version=snapshot_version, snapshot_time=snapshot_time)
        trajectory = Trajectory(out)
        trajectory.event("build_step", step="enrich", status="completed")
        result = evaluate_catalog(out)
        append_build_log(out, "Evaluation result:\n\n```text\n" + format_eval(result) + "\n```")
        trajectory.event("build_step", step="eval", status="completed", ok=result.ok)
        trajectory.save()
        return format_eval(result)
    except Exception as exc:
        trajectory = Trajectory(out)
        trajectory.event("build_step", step="build", status="failed", error=str(exc))
        append_build_log(out, f"Build failed: `{exc}`")
        trajectory.save()
        raise
