-- CityScout schema. Idempotent: safe to apply on every run.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;

DO $$ BEGIN
    CREATE DOMAIN tri AS text NOT NULL DEFAULT 'unknown' CHECK (VALUE IN ('yes', 'no', 'unknown'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS places (
    osm_type        char(1)  NOT NULL,          -- n / w / r
    osm_id          bigint   NOT NULL,
    city            text     NOT NULL,
    name            text,
    category        text     NOT NULL,
    geom            geometry(Point, 4326) NOT NULL,
    address         text,
    cuisine         text[]   NOT NULL DEFAULT '{}',
    wifi            tri,
    outdoor_seating tri,
    vegan           tri,
    vegetarian      tri,
    wheelchair      tri,
    opening_hours   text,                        -- raw OSM value
    open_bits       bit(672),                    -- bit d*96+q = open at quarter q of day d (Mo=0)
    hours_state     text CHECK (hours_state IN ('ok', 'unknown', 'unparsed')),  -- NULL = no hours tag
    fresh_date      date,                        -- check_date:opening_hours -> check_date -> edit time
    tags            jsonb    NOT NULL,
    content_hash    text     NOT NULL,
    PRIMARY KEY (osm_type, osm_id)
);
CREATE INDEX IF NOT EXISTS places_geom_idx ON places USING gist (geom);
CREATE INDEX IF NOT EXISTS places_city_cat_idx ON places (city, category);

CREATE TABLE IF NOT EXISTS areas (
    id    serial PRIMARY KEY,
    city  text NOT NULL,
    name  text NOT NULL,
    level int  NOT NULL,                         -- 9 = district, 10 = neighborhood
    osm_id bigint NOT NULL,
    geom  geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS areas_geom_idx ON areas USING gist (geom);

CREATE TABLE IF NOT EXISTS anchors (
    id           serial PRIMARY KEY,
    city         text NOT NULL,
    norm_name    text NOT NULL,
    display_name text NOT NULL,
    kind         text NOT NULL CHECK (kind IN ('station', 'kiez', 'street')),
    cluster      int  NOT NULL,                  -- 1..n among anchors with the same kind + norm_name
    geom         geometry(Geometry, 4326) NOT NULL   -- point, or merged line for streets
);
CREATE INDEX IF NOT EXISTS anchors_geom_idx ON anchors USING gist (geom);
CREATE INDEX IF NOT EXISTS anchors_name_idx ON anchors (city, norm_name);

-- Retrieval (M2): one short text per place, its full-text vector and its embedding.
CREATE EXTENSION IF NOT EXISTS unaccent;
ALTER TABLE places ADD COLUMN IF NOT EXISTS doc        text;
ALTER TABLE places ADD COLUMN IF NOT EXISTS doc_tsv    tsvector;
ALTER TABLE places ADD COLUMN IF NOT EXISTS embedding  vector(1024);
ALTER TABLE places ADD COLUMN IF NOT EXISTS embed_hash text;   -- sha1(model + doc) the embedding was made from
DO $$ BEGIN   -- M5: e5 (384) -> jina-embeddings-v5-text-small (1024); the embed step refills the column
    IF (SELECT atttypmod FROM pg_attribute WHERE attrelid = 'places'::regclass AND attname = 'embedding') <> 1024 THEN
        ALTER TABLE places DROP COLUMN embedding;
        ALTER TABLE places ADD COLUMN embedding vector(1024);
        UPDATE places SET embed_hash = NULL;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS places_doc_tsv_idx ON places USING gin (doc_tsv);

-- Agent (M3): fuzzy suggestions when a place name is unknown.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Cost (M4): answers cached by normalized plan + language + 15-minute slot (agent.plan_key). Cleared by ingest.
CREATE TABLE IF NOT EXISTS plan_cache (
    key     text PRIMARY KEY,
    answer  text NOT NULL,
    places  jsonb NOT NULL,
    created timestamptz NOT NULL DEFAULT now()
);
