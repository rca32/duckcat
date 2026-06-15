from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Iterable


RAW_EXTENSIONS = {".csv", ".parquet", ".json", ".jsonl", ".ndjson"}
DOC_EXTENSIONS = {".md", ".markdown", ".txt", ".rst"}
SQL_EXTENSIONS = {".sql"}


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def slugify(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "item"


def relation_name(path: Path) -> str:
    name = path.name
    for suffix in [".csv", ".parquet", ".jsonl", ".ndjson", ".json"]:
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
            break
    candidate = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip().lower()).strip("_")
    if not candidate:
        candidate = "asset"
    if candidate[0].isdigit():
        candidate = f"t_{candidate}"
    return candidate


def sha256_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def frontmatter(data: dict[str, object]) -> str:
    lines = ["---"]
    for key, value in data.items():
        if isinstance(value, bool):
            rendered = "true" if value else "false"
        elif value is None:
            rendered = "null"
        elif isinstance(value, (int, float)):
            rendered = str(value)
        else:
            rendered = '"' + str(value).replace('"', '\\"') + '"'
        lines.append(f"{key}: {rendered}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def write_text_preserving_manual(path: Path, generated: str) -> None:
    marker = "<!-- duckcat:manual -->"
    if path.exists():
        current = read_text(path)
        if marker in current:
            generated = generated.rstrip() + "\n\n" + marker + current.split(marker, 1)[1]
    ensure_dir(path.parent)
    path.write_text(generated.rstrip() + "\n", encoding="utf-8")


def iter_files(paths: Iterable[Path], extensions: set[str]) -> list[Path]:
    found: list[Path] = []
    for root in paths:
        if not root:
            continue
        if root.is_file() and root.suffix.lower() in extensions:
            found.append(root)
        elif root.is_dir():
            found.extend(
                p
                for p in root.rglob("*")
                if p.is_file() and p.suffix.lower() in extensions and not any(part.startswith(".") for part in p.parts)
            )
    return sorted(set(found))


def csv_header(path: Path) -> list[str]:
    if path.suffix.lower() != ".csv":
        return []
    try:
        first = path.read_text(encoding="utf-8", errors="replace").splitlines()[0]
    except IndexError:
        return []
    return [part.strip().strip('"') for part in first.split(",") if part.strip()]


def markdown_link(target: Path, label: str) -> str:
    return f"[{label}]({target.as_posix()})"
