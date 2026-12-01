# CityScout

A local discovery agent that answers questions about places in plain language. See [docs/design.md](docs/design.md).

Milestone 1 (data) is in place: OpenStreetMap places, areas and "near X" anchors in Postgres, plus a coverage report.

## Getting started

Needs Python 3.13 with [uv](https://docs.astral.sh/uv/), and Docker Desktop.

```powershell
copy .env.example .env
docker compose up -d --build --wait
uv sync
uv run python -m cityscout.ingest berlin
uv run python -m cityscout.report berlin
```

- `docker compose up` starts Postgres with PostGIS and pgvector, on port 5433.
- `ingest` downloads the Geofabrik extract into `data/` if it's missing, applies `src/cityscout/schema.sql` and loads places, areas and anchors. It takes about 2 minutes. You can re-run it: places whose content hash hasn't changed are skipped, and places that left the extract are deleted.
- `report` writes [docs/reports/berlin-coverage.md](docs/reports/berlin-coverage.md), including the results of the checks in [sql/checks.sql](sql/checks.sql).
- `uv run python -m cityscout.db` applies the schema on its own, and `uv run pytest` runs the tests.

## Adding a city

Copy `cities/berlin.toml`, then set the extract URL, the city's boundary relation id, timezone, country code, center, a holiday-free reference Monday and the admin levels. Nothing in the code is Berlin-specific.

Data © OpenStreetMap contributors, ODbL.
