# Ecommerce Build Flow

```bash
duckcat build \
  --ducklake ducklake:ecommerce.ducklake \
  --raw ./raw \
  --docs ./docs \
  --sql ./sql \
  --repo . \
  --out ./catalog
```

The build flow plans raw tables, creates or attaches DuckLake, ingests raw files,
applies SQL models, enriches table documentation, records decisions, and runs
`duckcat eval`.
