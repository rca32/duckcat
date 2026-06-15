from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


class DuckDBError(RuntimeError):
    pass


class DuckDBRunner:
    def __init__(self, ducklake: str | None = None):
        self.ducklake = ducklake
        self._python_duckdb = None
        try:
            import duckdb  # type: ignore

            self._python_duckdb = duckdb
        except Exception:
            self._python_duckdb = None

    def available(self) -> bool:
        return self._python_duckdb is not None or shutil.which("duckdb") is not None

    def attach_prefix(self) -> str:
        if not self.ducklake:
            return ""
        return f"INSTALL ducklake;\nATTACH '{self.ducklake}' AS lake;\nUSE lake;\n"

    def execute(self, sql: str) -> None:
        script = self.attach_prefix() + sql
        if self._python_duckdb is not None:
            con = self._python_duckdb.connect()
            try:
                con.execute(script)
            finally:
                con.close()
            return
        duckdb_bin = shutil.which("duckdb")
        if not duckdb_bin:
            raise DuckDBError("DuckDB is not available. Install the duckdb Python package or duckdb CLI.")
        proc = subprocess.run([duckdb_bin, "-c", script], text=True, capture_output=True, check=False)
        if proc.returncode != 0:
            raise DuckDBError(proc.stderr.strip() or proc.stdout.strip() or "duckdb command failed")

    def query(self, sql: str) -> list[dict[str, Any]]:
        script = self.attach_prefix() + sql
        if self._python_duckdb is not None:
            con = self._python_duckdb.connect()
            try:
                result = con.execute(script)
                columns = [desc[0] for desc in result.description or []]
                return [dict(zip(columns, row)) for row in result.fetchall()]
            finally:
                con.close()
        duckdb_bin = shutil.which("duckdb")
        if not duckdb_bin:
            raise DuckDBError("DuckDB is not available. Install the duckdb Python package or duckdb CLI.")
        with tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            wrapped = self.attach_prefix() + f"COPY ({sql}) TO '{tmp_path.as_posix()}' (FORMAT JSON);"
            proc = subprocess.run([duckdb_bin, "-c", wrapped], text=True, capture_output=True, check=False)
            if proc.returncode != 0:
                raise DuckDBError(proc.stderr.strip() or proc.stdout.strip() or "duckdb query failed")
            text = tmp_path.read_text(encoding="utf-8").strip()
            if not text:
                return []
            return [json.loads(line) for line in text.splitlines()]
        finally:
            tmp_path.unlink(missing_ok=True)


def quote_path(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def quote_ident(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'
