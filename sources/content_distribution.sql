-- S2 Content Distribution (MySQL, database content_distribution). camelCase columns, DATETIME in Vietnam time, no creator id anywhere.

CREATE TABLE impression (
    impressionId  VARCHAR(64) PRIMARY KEY,
    requestId     VARCHAR(64),
    videoId       VARCHAR(16),        -- upper case, form V000123456
    viewerId      VARCHAR(64),
    surface       VARCHAR(16),        -- FOR_YOU, SEARCH, EXPLORE, PROFILE
    slot          INT,
    servedAt      DATETIME(3),        -- Vietnam time
    clicked       TINYINT(1),
    dwellMs       INT,
    model         JSON,               -- {"name": ..., "version": ...}
    exp           JSON                -- {"bucket": "A"}
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX idx_impression_servedat ON impression (servedAt);

-- This table is a sample of the event log.

CREATE TABLE impression_daily (
    statDate     DATE,
    videoId      VARCHAR(16),
    impressions  BIGINT,
    clicks       BIGINT,
    updatedAt    DATETIME(3),
    PRIMARY KEY (statDate, videoId)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX idx_impression_daily_updatedat ON impression_daily (updatedAt);

-- The full daily rollup of impressions per video.

CREATE TABLE capacity_forecast (
    month         CHAR(7),            -- 2026-06
    surface       VARCHAR(16),
    forecastImpr  BIGINT,
    createdAt     DATETIME(3),
    PRIMARY KEY (month, surface)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
