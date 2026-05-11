-- Hali database schema
-- Run once on a fresh PostgreSQL + PostGIS instance
-- All geometry stored in WGS84 (EPSG:4326)

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_topology;

-- ── River gauge reference data ──────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS river_gauges (
    id              SERIAL PRIMARY KEY,
    station_id      TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    river           TEXT NOT NULL,
    location        GEOMETRY(POINT, 4326) NOT NULL,
    bankfull_stage_m FLOAT NOT NULL,           -- bank-full stage in metres
    bankfull_source  TEXT NOT NULL,             -- where this threshold came from
    active          BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_river_gauges_location ON river_gauges USING GIST(location);
CREATE INDEX idx_river_gauges_river ON river_gauges(river);

-- ── Live gauge readings (append-only) ───────────────────────────────────────

CREATE TABLE IF NOT EXISTS gauge_readings (
    id              SERIAL PRIMARY KEY,
    station_id      TEXT NOT NULL REFERENCES river_gauges(station_id),
    recorded_at     TIMESTAMPTZ NOT NULL,
    stage_m         FLOAT NOT NULL,
    bank_fill_ratio FLOAT NOT NULL,            -- stage_m / bankfull_stage_m
    risk_level      TEXT NOT NULL,             -- LOW | MEDIUM | HIGH | CRITICAL
    source          TEXT NOT NULL,             -- wra | grdc | manual
    raw_payload     JSONB,                     -- original API response for audit
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_gauge_readings_station ON gauge_readings(station_id, recorded_at DESC);
CREATE INDEX idx_gauge_readings_time ON gauge_readings(recorded_at DESC);

-- ── River segments (computed risk output) ───────────────────────────────────

CREATE TABLE IF NOT EXISTS river_segments (
    id                  SERIAL PRIMARY KEY,
    name                TEXT NOT NULL,
    river               TEXT NOT NULL,
    geometry            GEOMETRY(LINESTRING, 4326) NOT NULL,
    upstream_station_id TEXT REFERENCES river_gauges(station_id),
    catchment_boundary  GEOMETRY(POLYGON, 4326),   -- D8-derived catchment polygon
    current_risk_level  TEXT,
    current_risk_score  FLOAT,                     -- composite 0-1
    last_updated        TIMESTAMPTZ
);

CREATE INDEX idx_river_segments_geometry ON river_segments USING GIST(geometry);

-- ── Rainfall readings ───────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS rainfall_readings (
    id          SERIAL PRIMARY KEY,
    source      TEXT NOT NULL,                 -- open_meteo | tahmo
    station_id  TEXT,                          -- TAHMO station id if applicable
    recorded_at TIMESTAMPTZ NOT NULL,
    location    GEOMETRY(POINT, 4326),
    catchment_id INT REFERENCES river_segments(id),
    mm_1h       FLOAT,
    mm_6h       FLOAT,
    mm_24h      FLOAT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_rainfall_readings_catchment ON rainfall_readings(catchment_id, recorded_at DESC);

-- ── Soil moisture readings ──────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS soil_moisture_readings (
    id                  SERIAL PRIMARY KEY,
    catchment_id        INT REFERENCES river_segments(id),
    recorded_at         TIMESTAMPTZ NOT NULL,
    moisture_fraction   FLOAT NOT NULL,        -- 0.0 (dry) to 1.0 (saturated)
    runoff_multiplier   FLOAT NOT NULL,        -- 1.0 to 1.8
    source              TEXT DEFAULT 'nasa_smap',
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

-- ── Dam reference data ──────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS dams (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    river       TEXT NOT NULL,
    location    GEOMETRY(POINT, 4326),
    capacity_mm3 FLOAT,
    operator    TEXT,
    active      BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS dam_readings (
    id              SERIAL PRIMARY KEY,
    dam_id          INT REFERENCES dams(id),
    recorded_at     TIMESTAMPTZ NOT NULL,
    storage_pct     FLOAT NOT NULL,            -- 0-100%
    release_m3s     FLOAT,                     -- active release if known
    source          TEXT NOT NULL,             -- kengen_report | manual
    entered_by      TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ── Settlements ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS settlements (
    id              SERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    boundary        GEOMETRY(POLYGON, 4326) NOT NULL,
    pop_estimate    INT,                       -- WorldPop 2020 constrained
    pop_source      TEXT DEFAULT 'worldpop_2020_constrained',
    pop_date        TEXT DEFAULT '2020',
    river           TEXT,                      -- primary flood risk river
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_settlements_boundary ON settlements USING GIST(boundary);

-- ── Flood events (computed by Engine 2) ─────────────────────────────────────

CREATE TABLE IF NOT EXISTS flood_events (
    id                          SERIAL PRIMARY KEY,
    triggered_at                TIMESTAMPTZ NOT NULL,
    closed_at                   TIMESTAMPTZ,
    river                       TEXT NOT NULL,
    segment_id                  INT REFERENCES river_segments(id),
    burst_risk_location         GEOMETRY(POINT, 4326),
    inundation_extent           GEOMETRY(MULTIPOLYGON, 4326),
    affected_settlement_ids     INT[],
    estimated_population_in_path INT,
    pop_estimate_basis          TEXT DEFAULT 'worldpop_2020_100m_grid',
    time_window_low_h           FLOAT,         -- Manning's optimistic
    time_window_high_h          FLOAT,         -- Manning's conservative
    time_window_basis           TEXT DEFAULT 'mannings_equation_srtm_slope',
    wse_m                       FLOAT,         -- water surface elevation used
    active                      BOOLEAN DEFAULT TRUE,
    created_at                  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_flood_events_active ON flood_events(active, triggered_at DESC);

-- ── Blockage candidates (Engine 2 — classifier output) ──────────────────────

CREATE TABLE IF NOT EXISTS blockage_candidates (
    id              SERIAL PRIMARY KEY,
    location        GEOMETRY(POINT, 4326) NOT NULL,
    waterway_ref    TEXT,                      -- OSM waterway id
    segment_id      INT REFERENCES river_segments(id),
    detected_at     TIMESTAMPTZ NOT NULL,
    confidence_score FLOAT NOT NULL,           -- 0.0 to 1.0
    sentinel2_date  DATE,                      -- image date used for detection
    status          TEXT DEFAULT 'unverified', -- unverified | confirmed | cleared | false_positive
    verified_at     TIMESTAMPTZ,
    verified_by     TEXT,
    verification_notes TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_blockage_candidates_location ON blockage_candidates USING GIST(location);
CREATE INDEX idx_blockage_candidates_status ON blockage_candidates(status);

-- ── Crossing points (Engine 3) ───────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS crossing_points (
    id                          SERIAL PRIMARY KEY,
    name                        TEXT NOT NULL,
    location                    GEOMETRY(POINT, 4326) NOT NULL,
    river                       TEXT NOT NULL,
    segment_id                  INT REFERENCES river_segments(id),
    structure_type              TEXT NOT NULL, -- bridge|footbridge|ford|informal|none
    osm_id                      TEXT,          -- OpenStreetMap node id if sourced from OSM
    river_width_min_m           FLOAT,         -- Sentinel-2 10m pixel lower bound
    river_width_max_m           FLOAT,         -- Sentinel-2 10m pixel upper bound
    bank_elev_a_m               FLOAT,         -- Copernicus DEM elevation side A
    bank_elev_b_m               FLOAT,         -- Copernicus DEM elevation side B
    pop_500m_est                INT,           -- WorldPop within 500m both banks
    pop_500m_basis              TEXT DEFAULT 'worldpop_2020_100m_grid',
    dist_to_nearest_alt_m       FLOAT,         -- straight-line to nearest other crossing
    nearest_alt_crossing_id     INT,
    mapped_destinations         JSONB,         -- {schools:[], health:[], markets:[]} from OSM
    priority_score              FLOAT,         -- 0-100 composite score
    structure_recommendation    TEXT,
    current_status              TEXT,          -- safe|caution|do_not_cross|destroyed
    status_last_updated         TIMESTAMPTZ,
    notes                       TEXT,
    created_at                  TIMESTAMPTZ DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_crossing_points_location ON crossing_points USING GIST(location);
CREATE INDEX idx_crossing_points_river ON crossing_points(river);
CREATE INDEX idx_crossing_points_priority ON crossing_points(priority_score DESC NULLS LAST);

-- ── Crossing status log (append-only) ───────────────────────────────────────

CREATE TABLE IF NOT EXISTS crossing_status_log (
    id              SERIAL PRIMARY KEY,
    crossing_id     INT NOT NULL REFERENCES crossing_points(id),
    recorded_at     TIMESTAMPTZ NOT NULL,
    status          TEXT NOT NULL,
    water_depth_est_m FLOAT,
    data_basis      TEXT NOT NULL,             -- describes what inputs drove this status
    river_risk_level TEXT,
    bank_fill_ratio  FLOAT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_crossing_status_log_crossing ON crossing_status_log(crossing_id, recorded_at DESC);

-- ── Crossing incidents ──────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS crossing_incidents (
    id              SERIAL PRIMARY KEY,
    crossing_id     INT NOT NULL REFERENCES crossing_points(id),
    incident_date   DATE NOT NULL,
    severity        TEXT NOT NULL,             -- fatality | injury | near_miss
    fatality_count  INT DEFAULT 0,
    source          TEXT NOT NULL,             -- kenya_red_cross | ocha | local_news | community_report
    source_url      TEXT,
    notes           TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ── Alert registrations ─────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS alert_registrations (
    id              SERIAL PRIMARY KEY,
    phone_number    TEXT NOT NULL,
    channel         TEXT NOT NULL DEFAULT 'sms', -- sms | whatsapp | ussd
    crossing_ids    INT[] NOT NULL,
    active          BOOLEAN DEFAULT TRUE,
    registered_at   TIMESTAMPTZ DEFAULT NOW(),
    last_alerted_at TIMESTAMPTZ
);

CREATE INDEX idx_alert_registrations_phone ON alert_registrations(phone_number);

-- ── Alert dispatch log ──────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS alert_dispatch_log (
    id              SERIAL PRIMARY KEY,
    crossing_id     INT REFERENCES crossing_points(id),
    status_trigger  TEXT NOT NULL,
    channel         TEXT NOT NULL,
    recipients_count INT NOT NULL,
    message_text    TEXT NOT NULL,
    dispatched_at   TIMESTAMPTZ DEFAULT NOW(),
    at_response     JSONB,                     -- Africa's Talking API response
    delivery_status TEXT DEFAULT 'queued'      -- queued | sent | failed
);

-- ── Decision log ────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS decision_log (
    id              SERIAL PRIMARY KEY,
    event_id        INT REFERENCES flood_events(id),
    action_taken    TEXT NOT NULL,
    action_type     TEXT,                      -- evacuate | clear_blockage | pre_position | alert_dispatch | other
    crossing_id     INT REFERENCES crossing_points(id),
    taken_at        TIMESTAMPTZ DEFAULT NOW(),
    taken_by        TEXT,                      -- user identifier
    outcome         TEXT,
    notes           TEXT
);

-- ── Infrastructure priority snapshots ───────────────────────────────────────

CREATE TABLE IF NOT EXISTS priority_snapshots (
    id                  SERIAL PRIMARY KEY,
    crossing_id         INT NOT NULL REFERENCES crossing_points(id),
    snapshot_date       DATE NOT NULL,
    priority_score      FLOAT NOT NULL,
    demand_score        FLOAT,
    closure_freq_score  FLOAT,
    incident_score      FLOAT,
    structure_score     FLOAT,
    weights_used        JSONB,                 -- records weight config at snapshot time
    created_at          TIMESTAMPTZ DEFAULT NOW()
);
