-- The legacy schema, as it exists in production. Owned by the Perl app;
-- the migration must not change it until the legacy app is switched off.

CREATE TABLE IF NOT EXISTS videos (
    id           varchar(64) PRIMARY KEY,
    title        text,
    views        varchar(32),          -- text since the 2013 CSV import: '1,234' happens
    likes        integer,
    dislikes     integer,
    published_at timestamp NOT NULL    -- no time zone, server time (UTC)
);

CREATE TABLE IF NOT EXISTS legacy_ratings (
    video_id   varchar(64) PRIMARY KEY,
    rating     varchar(16) NOT NULL,   -- Perl's number formatting: '3', '-0.19', '15.03'
    tier       varchar(8)  NOT NULL,
    updated_at timestamp   NOT NULL
);
