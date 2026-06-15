@/home/infomax/.codex/RTK.md

# Agent Instructions

This repository is a **Codex plugin project** named `ducklake-knowledge-pack`.
Its purpose is to package a Codex skill, supporting assets, and the `duckcat`
CLI so Codex can build DuckLake data lakes and maintain Codex-readable
knowledge packs.

## Project Contract

- Treat `duckcat` as the core product surface. Codex plugin behavior should wrap
  the CLI workflow instead of replacing it.
- Keep the plugin CLI-first unless a real MCP, app, or hook adapter is added and
  validated.
- Keep `ducklake-knowledge-pack/skills/ducklake-knowledge-pack/SKILL.md`,
  `ducklake-knowledge-pack/scripts/duckcat/`, and `SPECS.md` consistent with
  each other.
- Use DuckLake metadata as the fact layer for schema, snapshots, files,
  partitions, and statistics.
- Treat inferred business meaning as an assumption unless supported by docs,
  SQL, code, or decision records.

## Required Command Prefix

Follow the imported RTK instruction: prefix shell commands with `rtk`.

Examples:

```bash
rtk git status --short
rtk python3 -m unittest discover -s tests
rtk duckcat eval --catalog ./catalog
```

## Development Workflow

1. Inspect the existing code and `SPECS.md` before changing behavior.
2. Prefer small, scoped edits that preserve the current CLI contract.
3. Update tests when behavior changes.
4. Run the relevant test command before finishing whenever possible.
5. Do not revert user changes or unrelated files.

## DuckLake Mutation Rules

- Present a short plan before running commands that create, attach, ingest into,
  or mutate a DuckLake.
- Do not run destructive SQL such as `DROP`, overwrite-style
  `CREATE OR REPLACE`, bulk `DELETE`, or bulk `UPDATE` unless the user
  explicitly requested it.
- Record build decisions, applied SQL, failed SQL, snapshot information, and
  generated files in the knowledge pack.
- After mutation work, run metadata discovery or enrichment and evaluate the
  generated pack when feasible.

## Generated Catalog Rules

- Generated knowledge packs should remain human-reviewable Markdown plus YAML
  frontmatter.
- Preserve manual edits when possible, especially content below a
  `<!-- duckcat:manual -->` marker.
- Do not claim primary keys, foreign keys, uniqueness, or quality checks from
  DuckLake format metadata alone.
- Keep lineage and routing deterministic first: build decisions, metadata,
  direct SQL references, file path matches, strong column overlap, tags, then
  weak textual mentions.

## Verification

Use the standard unit test suite for general changes:

```bash
rtk python3 -m unittest discover -s tests
```

For installed CLI checks:

```bash
rtk duckcat --version
rtk duckcat --help
```

For local fallback checks:

```bash
rtk python3 ducklake-knowledge-pack/scripts/duckcat/cli.py --help
```

