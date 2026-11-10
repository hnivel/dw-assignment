-- S1 Video Analytics (PostgreSQL, database video_analytics).

CREATE TABLE video_catalog (
    video_id      TEXT PRIMARY KEY,   -- v000123456
    owner_id      BIGINT,             -- CRM numeric id, e.g. 123
    title         TEXT,
    category_id   TEXT,               -- legacy code: 101 = Education, ent, music, tech, general, unknown codes possible
    duration_sec  INT,
    upload_ts     BIGINT,             -- epoch ms UTC
    visibility    TEXT,
    lang          TEXT,
    monetizable   BOOLEAN,
    removed_ts    BIGINT NULL,
    updated_ts    BIGINT NOT NULL     -- epoch ms UTC; when the catalog row was written, may lag the upload
);

CREATE TABLE play_events (
    event_id       TEXT NOT NULL,     -- no unique key: duplicates happen
    video_id       TEXT,
    creator_id     BIGINT,            -- CRM numeric id
    viewer_hash    TEXT,
    event_ts       BIGINT,            -- epoch ms UTC
    watch_sec      INT,
    video_len_sec  INT,
    autoplay       BOOLEAN,
    surface        TEXT,              -- lower case, e.g. foryou
    device         TEXT,
    app_ver        TEXT,
    geo_country    TEXT
);

CREATE INDEX idx_play_events_event_ts ON play_events (event_ts);

CREATE TABLE video_daily_stats (
    video_id         TEXT,
    stat_date        DATE,
    views_total      BIGINT,
    views_5s         BIGINT,          -- qualified views: watched at least 5 s
    avg_watch_pct    NUMERIC(5,2),    -- 0 to 100
    watch_sec_total  BIGINT,
    likes            BIGINT,
    comments         BIGINT,
    shares           BIGINT,
    saves            BIGINT,
    follows_gained   BIGINT,
    updated_at       TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (video_id, stat_date)
);

CREATE INDEX idx_video_daily_stats_updated_at ON video_daily_stats (updated_at);
