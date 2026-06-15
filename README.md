# DuckLake Knowledge Pack

DuckLake Knowledge Pack is a **Codex plugin** for building DuckLake-backed data
lakes with DuckDB while maintaining a file-based, Codex-readable knowledge pack
beside the lake.

The plugin is CLI-first. Its core execution surface is the `duckcat` command,
and the Codex plugin layer teaches Codex when to call that command, how to plan
DuckLake mutations, and how to verify the generated catalog artifacts.

## What It Does

- Builds or attaches DuckLake data lakes from raw CSV, Parquet, JSON, SQL, and
  dbt artifacts.
- Records schema, snapshots, file manifests, lineage, queries, build decisions,
  and refinement state under a generated `catalog/` directory.
- Uses DuckLake metadata as the source-of-truth fact layer for schema, snapshot,
  file, partition, and statistics information.
- Keeps the workflow reproducible through the same `duckcat` CLI that Codex,
  humans, and CI can run.

## Repository Layout

```text
.
├── SPECS.md
├── ducklake-knowledge-pack/
│   ├── assets/
│   ├── pyproject.toml
│   ├── scripts/duckcat/
│   └── skills/ducklake-knowledge-pack/SKILL.md
└── tests/
```

Important paths:

- `ducklake-knowledge-pack/skills/ducklake-knowledge-pack/SKILL.md` is the Codex
  skill entrypoint and installed-project contract for this plugin.
- `ducklake-knowledge-pack/scripts/duckcat/cli.py` implements the `duckcat`
  command.
- `SPECS.md` contains the product and implementation design.
- `tests/test_duckcat_cli.py` covers the current CLI behavior.

## Install For Development

From the repository root:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -e ./ducklake-knowledge-pack
```

DuckDB support is optional for catalog-only commands, but required for commands
that attach or mutate a live DuckLake:

```bash
python3 -m pip install -e "./ducklake-knowledge-pack[duckdb]"
```

After installation:

```bash
duckcat --version
duckcat --help
```

During early plugin development, the local fallback entrypoint is also valid:

```bash
python3 ducklake-knowledge-pack/scripts/duckcat/cli.py --help
```

## CLI Usage

Create a build plan:

```bash
duckcat plan \
  --raw ./raw \
  --docs ./docs \
  --sql ./sql \
  --dbt ./target \
  --repo . \
  --out ./catalog/build-plan.md
```

Create or attach a DuckLake:

```bash
duckcat create-lake \
  --ducklake ducklake:ecommerce.ducklake \
  --data-path ./ecommerce.ducklake.files \
  --out ./catalog
```

Ingest raw files and generate catalog artifacts:

```bash
duckcat ingest \
  --ducklake ducklake:ecommerce.ducklake \
  --raw ./raw \
  --out ./catalog
```

Run transformation SQL:

```bash
duckcat model \
  --ducklake ducklake:ecommerce.ducklake \
  --sql ./sql/monthly_revenue.sql \
  --out ./catalog
```

Run the full workflow:

```bash
duckcat build \
  --ducklake ducklake:ecommerce.ducklake \
  --raw ./raw \
  --docs ./docs \
  --sql ./sql \
  --dbt ./target \
  --repo . \
  --out ./catalog
```

Refine and evaluate an existing knowledge pack:

```bash
duckcat refine --catalog ./catalog --instruction "Clarify the refund caveat for orders."
duckcat eval --catalog ./catalog
duckcat eval --catalog ./catalog --ducklake ducklake:ecommerce.ducklake
```

Use `--snapshot-version` or `--snapshot-time` with discovery-backed commands
when a specific DuckLake snapshot is required.

## Codex Plugin Scope

This repository is explicitly a **Codex plugin project**. The plugin bundle is
intended to contain:

- a Codex skill under `skills/`,
- the deterministic `duckcat` CLI under `scripts/`,
- reusable examples and templates under `assets/`.

The plugin does not claim MCP or app integration unless those adapter files are
actually added. The CLI remains the source of truth for build, enrich, refine,
and eval behavior.

When installed in another Codex project, the project-facing instructions live in
the plugin metadata and `skills/ducklake-knowledge-pack/SKILL.md`. A consuming
project may add a short `AGENTS.md` hint that says to use the installed
DuckLake Knowledge Pack skill for DuckLake catalog work, but it should not need
to duplicate the workflow. The skill should route Codex to the same `duckcat`
commands that humans and CI can run.

## License

This project is licensed under the Apache License 2.0. See `LICENSE`.

## Safety Model

- Present a short build plan before DuckLake mutation work.
- Keep destructive SQL out of default workflows.
- Do not run `DROP`, overwrite-style `CREATE OR REPLACE`, or bulk
  `DELETE`/`UPDATE` unless the user explicitly requested it.
- Preserve manual Markdown sections when possible, especially content below
  `<!-- duckcat:manual -->`.
- Record applied and failed SQL in `catalog/build-log.md` and
  `catalog/trajectory.json`.

## Test

```bash
python3 -m unittest discover -s tests
```

The current test suite includes commands that do not require DuckDB and mocked
DuckDB/DuckLake mutation paths. Install the `duckdb` extra to test live DuckLake
workflows locally.
