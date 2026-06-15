---
name: ducklake-knowledge-pack
description: Build DuckLake datalakes with DuckDB and maintain a file-based Codex-readable knowledge pack containing schema, lineage, file manifests, decisions, queries, build trajectory, refinement state, and evaluation results.
---

# DuckLake Knowledge Pack

Use this skill when the user asks to build, inspect, enrich, refine, or evaluate a DuckLake-backed data lake and its `catalog/` knowledge pack.

## Installed Project Model

When this plugin is installed in another Codex project, this skill is the
project-facing contract Codex should use for DuckLake knowledge-pack work. The
plugin does not add a native Codex command by itself; it teaches Codex when and
how to call the reproducible `duckcat` CLI from the shell.

In consumer projects, prefer this skill whenever the user asks for any of these
tasks:

- Build or attach a DuckLake and produce a `catalog/` knowledge pack.
- Ingest raw CSV, Parquet, JSON, SQL, or dbt artifacts into a DuckLake.
- Enrich, refine, or evaluate an existing DuckLake-backed knowledge pack.
- Keep build decisions, metadata discovery, lineage, and catalog files aligned.

Treat `duckcat` as the core execution surface for people, Codex, and CI. Keep
project-specific `AGENTS.md` instructions as optional routing hints; they should
point Codex to this skill and the `duckcat` CLI rather than redefining the
workflow.

## Workflow

1. Inspect the workspace for raw data, DuckLake URI hints, `catalog/`, `docs/`, `sql/`, `dbt/`, and source code.
2. Prefer the `duckcat` executable if it is on `PATH`; otherwise run the plugin-local fallback:

   ```bash
   python3 <plugin-root>/scripts/duckcat/cli.py <subcommand> ...
   ```

3. For build requests, present a short build plan before mutating DuckLake data. Include the DuckLake URI, raw inputs, SQL files, docs, output catalog path, and the high-level SQL operations.
4. Execute DuckDB/DuckLake mutations only within the user-requested build scope. Do not run destructive SQL such as `DROP`, overwrite-style `CREATE OR REPLACE`, or bulk `DELETE`/`UPDATE` unless the user explicitly requested it.
5. After each mutation, run metadata discovery or enrichment and update the knowledge pack files in the same work unit.
6. Preserve manual edits in generated Markdown when possible, especially content below a `<!-- duckcat:manual -->` marker.
7. Summarize generated files, applied SQL, snapshot information, and `duckcat eval` results.

## Commands

Plan a build:

```bash
duckcat plan --raw ./raw --docs ./docs --sql ./sql --dbt ./target --repo . --out ./catalog/build-plan.md
```

Create or attach a DuckLake:

```bash
duckcat create-lake --ducklake ducklake:ecommerce.ducklake --data-path ./ecommerce.ducklake.files --out ./catalog
```

Ingest raw files:

```bash
duckcat ingest --ducklake ducklake:ecommerce.ducklake --raw ./raw --out ./catalog
```

Run transformation SQL:

```bash
duckcat model --ducklake ducklake:ecommerce.ducklake --sql ./sql/monthly_revenue.sql --out ./catalog
duckcat model --ducklake ducklake:ecommerce.ducklake --dbt ./target --materialize-dbt --out ./catalog
```

Enrich an existing pack:

```bash
duckcat enrich --ducklake ducklake:ecommerce.ducklake --docs ./docs --sql ./sql --dbt ./target --repo . --out ./catalog
```

Run the full workflow:

```bash
duckcat build --ducklake ducklake:ecommerce.ducklake --raw ./raw --docs ./docs --sql ./sql --dbt ./target --repo . --out ./catalog
duckcat build --ducklake ducklake:ecommerce.ducklake --raw ./raw --dbt ./target --materialize-dbt --out ./catalog
```

Refine stored documentation without reattaching the lake:

```bash
duckcat refine --catalog ./catalog --instruction "Clarify the refund caveat for orders."
```

Evaluate the generated knowledge pack:

```bash
duckcat eval --catalog ./catalog
duckcat eval --catalog ./catalog --ducklake ducklake:ecommerce.ducklake
```

Use `--snapshot-version` or `--snapshot-time` with discovery-backed commands when the user asks to target a specific DuckLake snapshot.

## Grounding Rules

- Treat DuckLake metadata as the fact layer for schema, snapshot, file, partition, and statistics.
- Treat build decisions as assumptions unless verified by metadata or source evidence.
- Use business meaning only when docs, SQL, code, or decision records support it.
- Route context to an asset deterministically first: build decision and metadata matches, direct SQL references, file name/path matches, strong column overlap, tags, then weak textual mentions.
- Do not claim primary keys, foreign keys, unique constraints, or data quality checks from DuckLake format metadata alone.
- Keep generated knowledge pack files human-reviewable Markdown plus YAML frontmatter.
