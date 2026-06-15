from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..utils import DOC_EXTENSIONS, RAW_EXTENSIONS, SQL_EXTENSIONS, csv_header, iter_files, relation_name


@dataclass(frozen=True)
class RawAsset:
    path: Path
    table_name: str
    columns: list[str]


@dataclass(frozen=True)
class DbtModel:
    name: str
    path: Path
    relation_name: str
    columns: list[str]
    depends_on: list[str]
    description: str


@dataclass(frozen=True)
class SourceInventory:
    raw_assets: list[RawAsset]
    docs: list[Path]
    sql: list[Path]
    dbt_artifacts: list[Path]
    dbt_models: list[DbtModel]
    repo_files: list[Path]


def _artifact_files(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    for root in paths:
        if root.is_file() and root.name in {"manifest.json", "catalog.json", "run_results.json"}:
            found.append(root)
        elif root.is_dir():
            found.extend(
                p
                for p in root.rglob("*.json")
                if p.name in {"manifest.json", "catalog.json", "run_results.json"} and "node_modules" not in p.parts
            )
    return sorted(set(found))


def _load_json(path: Path) -> dict[str, object]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _dbt_models(artifacts: list[Path]) -> list[DbtModel]:
    manifests = [path for path in artifacts if path.name == "manifest.json"]
    catalog_columns: dict[str, list[str]] = {}
    for catalog_path in [path for path in artifacts if path.name == "catalog.json"]:
        catalog = _load_json(catalog_path)
        for unique_id, node in dict(catalog.get("nodes", {})).items():
            if isinstance(node, dict):
                columns = dict(node.get("columns", {}))
                catalog_columns[str(unique_id)] = sorted(str(name) for name in columns)
    models: list[DbtModel] = []
    for manifest_path in manifests:
        manifest = _load_json(manifest_path)
        for unique_id, node in dict(manifest.get("nodes", {})).items():
            if not isinstance(node, dict) or node.get("resource_type") != "model":
                continue
            columns = sorted(str(name) for name in dict(node.get("columns", {})))
            if not columns:
                columns = catalog_columns.get(str(unique_id), [])
            depends_on = dict(node.get("depends_on", {})).get("nodes", [])
            original_file_path = str(node.get("original_file_path") or node.get("path") or manifest_path)
            models.append(
                DbtModel(
                    name=str(node.get("name") or unique_id).split(".")[-1],
                    path=(manifest_path.parent / original_file_path).resolve()
                    if not Path(original_file_path).is_absolute()
                    else Path(original_file_path),
                    relation_name=str(node.get("relation_name") or node.get("alias") or node.get("name") or unique_id),
                    columns=columns,
                    depends_on=[str(item).split(".")[-1] for item in depends_on if isinstance(item, str)],
                    description=str(node.get("description") or ""),
                )
            )
    return sorted(models, key=lambda model: model.name)


def inspect_sources(
    raw: list[Path] | None = None,
    docs: list[Path] | None = None,
    sql: list[Path] | None = None,
    dbt: list[Path] | None = None,
    repo: Path | None = None,
) -> SourceInventory:
    raw_files = iter_files(raw or [], RAW_EXTENSIONS)
    docs_files = iter_files(docs or [], DOC_EXTENSIONS)
    sql_files = iter_files(sql or [], SQL_EXTENSIONS)
    dbt_artifacts = _artifact_files(dbt or [])
    dbt_models = _dbt_models(dbt_artifacts)
    repo_files: list[Path] = []
    if repo and repo.exists():
        repo_files = sorted(
            p
            for p in repo.rglob("*")
            if p.is_file()
            and p.suffix.lower() in {".py", ".js", ".ts", ".tsx", ".java", ".go", ".rs", ".rb", ".php", ".sql"}
            and ".git" not in p.parts
            and "node_modules" not in p.parts
        )
    assets = [RawAsset(path=p, table_name=relation_name(p), columns=csv_header(p)) for p in raw_files]
    return SourceInventory(
        raw_assets=assets,
        docs=docs_files,
        sql=sql_files,
        dbt_artifacts=dbt_artifacts,
        dbt_models=dbt_models,
        repo_files=repo_files[:500],
    )
