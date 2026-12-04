-- North Iceland Tourism Intelligence – kjarnaskema
-- Lög: raw (skrár á disk/S3) -> core (þetta skema) -> mart (sýnir)
BEGIN;

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE SCHEMA IF NOT EXISTS forecast;

-- Gagnaveitur (speglun af config/sources.yaml)
CREATE TABLE IF NOT EXISTS core.source (
    id              text PRIMARY KEY,           -- t.d. 'hagstofa'
    name            text NOT NULL,
    owner           text NOT NULL,
    homepage        text,
    license         text,
    notes           text
);

CREATE TABLE IF NOT EXISTS core.dataset (
    id              text PRIMARY KEY,           -- t.d. 'hagstofa.SAM01603'
    source_id       text NOT NULL REFERENCES core.source(id),
    native_id       text,
    title           text NOT NULL,
    url             text NOT NULL,
    access_method   text NOT NULL,              -- pxweb | wfs | pdf | csv_manual | request
    geo_level       text,                       -- municipality | region | north | national | site | airport | station
    time_grain      text,                       -- day | month | bimonth | quarter | year
    update_freq     text,
    automated       boolean NOT NULL DEFAULT false,
    definition      text,
    limitations     text
);

CREATE TABLE IF NOT EXISTS core.ingest_run (
    id              bigserial PRIMARY KEY,
    dataset_id      text NOT NULL REFERENCES core.dataset(id),
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    status          text NOT NULL DEFAULT 'running', -- running | ok | unchanged | failed
    raw_path        text,
    raw_sha256      text,
    publisher_updated_at timestamptz,
    rows_loaded     integer,
    message         text
);

-- Útgáfa = ein staðfest hleðsla gagnasafns; endurskoðanir verða nýjar útgáfur
CREATE TABLE IF NOT EXISTS core.vintage (
    id              bigserial PRIMARY KEY,
    dataset_id      text NOT NULL REFERENCES core.dataset(id),
    ingest_run_id   bigint NOT NULL REFERENCES core.ingest_run(id),
    retrieved_at    timestamptz NOT NULL,
    publisher_updated_at timestamptz,
    raw_sha256      text NOT NULL,
    UNIQUE (dataset_id, raw_sha256)
);

-- Landfræði með gildistíma (sameiningar sveitarfélaga)
CREATE TABLE IF NOT EXISTS core.geo (
    id              text PRIMARY KEY,           -- t.d. 'is', 'nordurland', 'ne', 'mun.akureyri', 'airport.AEY'
    level           text NOT NULL,              -- country | north | region | municipality | locality | site | airport | port | station
    name_is         text NOT NULL,
    name_en         text,
    parent_id       text REFERENCES core.geo(id),
    in_north        boolean NOT NULL DEFAULT false,
    valid_from      date,
    valid_to        date,
    lat             double precision,
    lon             double precision,
    notes           text
);

CREATE TABLE IF NOT EXISTS core.geo_alias (
    geo_id          text NOT NULL REFERENCES core.geo(id),
    source_id       text NOT NULL,              -- '*' = gildir alls staðar
    alias           text NOT NULL,
    PRIMARY KEY (source_id, alias)
);

CREATE TABLE IF NOT EXISTS core.series (
    id              bigserial PRIMARY KEY,
    dataset_id      text NOT NULL REFERENCES core.dataset(id),
    measure         text NOT NULL,              -- t.d. 'overnight_stays'
    unit            text NOT NULL,              -- t.d. 'count', 'isk_m', 'pct', 'vehicles_per_day'
    dims            jsonb NOT NULL DEFAULT '{}'::jsonb,  -- t.d. {"nationality":"Total"}
    dims_key        text GENERATED ALWAYS AS (dims::text) STORED,
    UNIQUE (dataset_id, measure, dims_key)
);

-- Gildi. value NULL + status 'unavailable' þýðir vantar – aldrei 0.
CREATE TABLE IF NOT EXISTS core.observation (
    series_id       bigint NOT NULL REFERENCES core.series(id),
    geo_id          text   NOT NULL REFERENCES core.geo(id),
    period          date   NOT NULL,            -- fyrsti dagur tímabils
    grain           text   NOT NULL,            -- day | month | bimonth | quarter | year
    value           double precision,
    status          text   NOT NULL DEFAULT 'measured'
                    CHECK (status IN ('measured','provisional','estimate','forecast','unavailable')),
    vintage_id      bigint NOT NULL REFERENCES core.vintage(id),
    PRIMARY KEY (series_id, geo_id, period, grain, vintage_id)
);
CREATE INDEX IF NOT EXISTS observation_lookup ON core.observation (series_id, geo_id, grain, period);

CREATE TABLE IF NOT EXISTS core.event (
    id              serial PRIMARY KEY,
    name            text NOT NULL,
    start_date      date NOT NULL,
    end_date        date,
    scope           text,
    notes           text
);

CREATE TABLE IF NOT EXISTS core.research (
    id              serial PRIMARY KEY,
    title           text NOT NULL,
    authors         text,
    publisher       text,
    year            integer,
    region          text,
    market          text,
    topics          text[],
    sample_size     text,
    period          text,
    method          text,
    limitations     text,
    key_findings    text,
    url             text
);

CREATE TABLE IF NOT EXISTS forecast.run (
    id              bigserial PRIMARY KEY,
    created_at      timestamptz NOT NULL DEFAULT now(),
    series_id       bigint NOT NULL REFERENCES core.series(id),
    geo_id          text NOT NULL REFERENCES core.geo(id),
    model           text NOT NULL,
    horizon_months  integer NOT NULL,
    backtest_mape   double precision,
    backtest_detail jsonb
);
CREATE TABLE IF NOT EXISTS forecast.point (
    run_id          bigint NOT NULL REFERENCES forecast.run(id),
    period          date NOT NULL,
    mean            double precision,
    lo80 double precision, hi80 double precision,
    lo95 double precision, hi95 double precision,
    PRIMARY KEY (run_id, period)
);

-- Nýjasta útgáfa hvers gildis
CREATE OR REPLACE VIEW core.observation_latest AS
SELECT DISTINCT ON (o.series_id, o.geo_id, o.period, o.grain)
       o.*
FROM core.observation o
JOIN core.vintage v ON v.id = o.vintage_id
ORDER BY o.series_id, o.geo_id, o.period, o.grain, v.retrieved_at DESC;

-- Flatt yfirlit til greiningar
CREATE OR REPLACE VIEW mart.obs AS
SELECT s.dataset_id, s.measure, s.unit, s.dims, g.id AS geo_id, g.level AS geo_level,
       g.name_is AS geo_name, g.in_north, o.period, o.grain, o.value, o.status
FROM core.observation_latest o
JOIN core.series s ON s.id = o.series_id
JOIN core.geo g ON g.id = o.geo_id;

COMMIT;
