#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from duckcat import __version__  # type: ignore
    from duckcat.build import build, create_lake, enrich, ingest, model, plan  # type: ignore
    from duckcat.eval import evaluate_catalog, format_eval  # type: ignore
    from duckcat.refine import refine_catalog  # type: ignore
else:
    from . import __version__
    from .build import build, create_lake, enrich, ingest, model, plan
    from .eval import evaluate_catalog, format_eval
    from .refine import refine_catalog


def paths(values: list[str] | None) -> list[Path]:
    return [Path(value) for value in values or []]


def add_common_sources(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--raw", action="append", default=[], help="Raw file or directory. Can be repeated.")
    parser.add_argument("--docs", action="append", default=[], help="Docs file or directory. Can be repeated.")
    parser.add_argument("--sql", action="append", default=[], help="SQL file or directory. Can be repeated.")
    parser.add_argument("--dbt", action="append", default=[], help="dbt artifact directory or manifest/catalog JSON. Can be repeated.")
    parser.add_argument("--repo", default=None, help="Repository root for code context.")


def add_snapshot_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--snapshot-version", type=int, default=None, help="Target DuckLake snapshot id.")
    parser.add_argument("--snapshot-time", default=None, help="Target DuckLake snapshot time, parsed by DuckDB as TIMESTAMPTZ.")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="duckcat", description="DuckLake knowledge pack builder")
    root.add_argument("--version", action="version", version=f"duckcat {__version__}")
    sub = root.add_subparsers(dest="command", required=True)

    p = sub.add_parser("plan", help="Inspect sources and write a build plan")
    add_common_sources(p)
    p.add_argument("--out", required=True, help="Output build-plan.md path")

    p = sub.add_parser("create-lake", help="Create or attach a DuckLake")
    p.add_argument("--ducklake", required=True)
    p.add_argument("--data-path", default=None)
    p.add_argument("--out", default="./catalog")
    add_snapshot_options(p)

    p = sub.add_parser("ingest", help="Ingest raw files into DuckLake")
    p.add_argument("--ducklake", required=True)
    p.add_argument("--raw", action="append", required=True)
    p.add_argument("--out", default="./catalog")
    add_snapshot_options(p)

    p = sub.add_parser("model", help="Apply transformation SQL")
    p.add_argument("--ducklake", required=True)
    p.add_argument("--sql", action="append", default=[])
    p.add_argument("--dbt", action="append", default=[], help="dbt artifact directory or manifest/catalog JSON. Can be repeated.")
    p.add_argument("--materialize-dbt", action="store_true", help="Materialize dbt model SQL as DuckLake views.")
    p.add_argument("--out", default="./catalog")
    add_snapshot_options(p)

    p = sub.add_parser("enrich", help="Generate or update catalog artifacts")
    add_common_sources(p)
    p.add_argument("--ducklake", default=None)
    p.add_argument("--out", default="./catalog")
    add_snapshot_options(p)

    p = sub.add_parser("build", help="Run plan, create-lake, ingest, model, enrich, and eval")
    add_common_sources(p)
    p.add_argument("--ducklake", required=True)
    p.add_argument("--data-path", default=None)
    p.add_argument("--materialize-dbt", action="store_true", help="Materialize dbt model SQL as DuckLake views.")
    p.add_argument("--out", default="./catalog")
    add_snapshot_options(p)

    p = sub.add_parser("refine", help="Record a refinement instruction")
    p.add_argument("--catalog", required=True)
    p.add_argument("--instruction", required=True)
    p.add_argument("--target", default=None)

    p = sub.add_parser("eval", help="Evaluate a knowledge pack")
    p.add_argument("--catalog", required=True)
    p.add_argument("--ducklake", default=None)
    add_snapshot_options(p)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "plan":
            plan(paths(args.raw), paths(args.docs), paths(args.sql), Path(args.out), Path(args.repo) if args.repo else None, dbt=paths(args.dbt))
            print(f"Wrote {args.out}")
        elif args.command == "create-lake":
            create_lake(
                args.ducklake,
                Path(args.data_path) if args.data_path else None,
                Path(args.out),
                snapshot_version=args.snapshot_version,
                snapshot_time=args.snapshot_time,
            )
            print(f"Created/attached {args.ducklake}")
        elif args.command == "ingest":
            ingest(args.ducklake, paths(args.raw), Path(args.out), snapshot_version=args.snapshot_version, snapshot_time=args.snapshot_time)
            print(f"Ingested raw assets into {args.ducklake}")
        elif args.command == "model":
            model(
                args.ducklake,
                paths(args.sql),
                Path(args.out),
                dbt=paths(args.dbt),
                materialize_dbt=args.materialize_dbt,
                snapshot_version=args.snapshot_version,
                snapshot_time=args.snapshot_time,
            )
            print(f"Applied model SQL to {args.ducklake}")
        elif args.command == "enrich":
            enrich(
                args.ducklake,
                paths(args.docs),
                paths(args.sql),
                Path(args.repo) if args.repo else None,
                Path(args.out),
                raw=paths(args.raw),
                dbt=paths(args.dbt),
                snapshot_version=args.snapshot_version,
                snapshot_time=args.snapshot_time,
            )
            print(f"Enriched {args.out}")
        elif args.command == "build":
            output = build(
                args.ducklake,
                paths(args.raw),
                paths(args.docs),
                paths(args.sql),
                Path(args.repo) if args.repo else None,
                Path(args.out),
                Path(args.data_path) if args.data_path else None,
                snapshot_version=args.snapshot_version,
                snapshot_time=args.snapshot_time,
                dbt=paths(args.dbt),
                materialize_dbt=args.materialize_dbt,
            )
            print(output)
        elif args.command == "refine":
            path = refine_catalog(Path(args.catalog), args.instruction, args.target)
            print(f"Wrote {path}")
        elif args.command == "eval":
            result = evaluate_catalog(
                Path(args.catalog),
                ducklake=args.ducklake,
                snapshot_version=args.snapshot_version,
                snapshot_time=args.snapshot_time,
            )
            print(format_eval(result))
            return 0 if result.ok else 1
    except Exception as exc:
        print(f"duckcat: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
