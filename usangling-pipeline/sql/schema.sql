-- USAngling social media data model (SQLite)
PRAGMA foreign_keys = ON;

-- One row per Facebook Page or Instagram account seen in any export.
-- Meta uses two ID schemes for the same Page (post exports vs. daily Insights
-- exports), so accounts are keyed by platform + name and both IDs are kept.
CREATE TABLE IF NOT EXISTS dim_account (
    account_key     TEXT PRIMARY KEY,          -- e.g. 'facebook:usa bass team'
    platform        TEXT NOT NULL CHECK (platform IN ('facebook','instagram')),
    account_name    TEXT NOT NULL,
    username        TEXT,
    post_export_id  TEXT,                      -- Page ID / Account ID in post exports
    insights_id     TEXT,                      -- Page ID in daily Audience exports
    team            TEXT,                      -- NULL for collaborators and affiliates
    is_managed      INTEGER NOT NULL DEFAULT 0,-- 1 = in USAngling's Business Suite
    account_type    TEXT NOT NULL DEFAULT 'collaborator', -- team | organization | affiliate | collaborator
    notes           TEXT
);

-- One row per post with lifetime metrics. FB and IG metrics are mapped
-- to shared names; platform-only metrics are NULL on the other platform.
CREATE TABLE IF NOT EXISTS fact_post (
    platform        TEXT NOT NULL,
    post_id         TEXT NOT NULL,
    account_key     TEXT NOT NULL REFERENCES dim_account(account_key),
    publish_time    TEXT NOT NULL,             -- 'YYYY-MM-DD HH:MM', Meta export time zone (Pacific)
    publish_date    TEXT NOT NULL,
    post_type       TEXT,                      -- photo | video | reel | link | text | carousel
    is_share        INTEGER,                   -- FB reshare of someone else's post
    is_crosspost    INTEGER,
    caption         TEXT,
    permalink       TEXT,
    duration_sec    REAL,
    views           INTEGER,
    reach           INTEGER,                   -- FB 'Viewers' / IG 'Reach'
    reactions       INTEGER,                   -- FB 'Reactions' / IG 'Likes'
    comments        INTEGER,
    shares          INTEGER,
    saves           INTEGER,                   -- IG only
    follows         INTEGER,                   -- IG only
    total_clicks    INTEGER,                   -- FB only
    link_clicks     INTEGER,                   -- FB only
    seconds_viewed  REAL,                      -- FB only, 2026 export only
    interactions    INTEGER,                   -- FB: reactions+comments+shares; IG: likes+comments+shares+saves
    source_file     TEXT NOT NULL,
    export_end      TEXT NOT NULL,             -- end date of the export window
    PRIMARY KEY (platform, post_id)
);

-- Daily page-level metrics from the Facebook 'Audience' exports.
CREATE TABLE IF NOT EXISTS fact_page_daily (
    account_key                 TEXT NOT NULL REFERENCES dim_account(account_key),
    date                        TEXT NOT NULL,
    unique_user_engagements     INTEGER,
    negative_feedback           INTEGER,
    neg_hide_all                INTEGER,
    neg_hide                    INTEGER,
    neg_report_spam             INTEGER,
    neg_unlike_page             INTEGER,
    neg_click_x                 INTEGER,
    unique_negative_feedback    INTEGER,
    source_file                 TEXT NOT NULL,
    PRIMARY KEY (account_key, date)
);

-- Every file loaded, keyed by content hash so re-uploads are skipped.
CREATE TABLE IF NOT EXISTS export_log (
    sha256      TEXT PRIMARY KEY,
    file_name   TEXT NOT NULL,
    kind        TEXT NOT NULL,
    rows_read   INTEGER NOT NULL,
    loaded_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_post_account_time ON fact_post(account_key, publish_time);
CREATE INDEX IF NOT EXISTS ix_daily_date ON fact_page_daily(date);
