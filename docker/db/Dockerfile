# Postgres 17 with pgvector + PostGIS (no official image ships both).
# The postgis/postgis:17 images are on Debian bullseye, which the PostgreSQL apt repo no longer
# serves, so start from the pgvector image and add PostGIS from apt instead.
FROM pgvector/pgvector:pg17
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-17-postgis-3 \
 && rm -rf /var/lib/apt/lists/*
