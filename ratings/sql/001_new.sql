-- New schema, owned by the FastAPI service. Lives next to the legacy tables
-- until the legacy ones are dropped (contract phase).

DO $$ BEGIN
    CREATE TYPE rating_tier AS ENUM ('hot', 'warm', 'cold');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS ratings (
    video_id    text PRIMARY KEY,
    score       numeric(12, 2) NOT NULL,
    tier        rating_tier    NOT NULL,
    as_of       timestamptz    NOT NULL,  -- the moment the age was measured at
    computed_at timestamptz    NOT NULL DEFAULT now()
);

-- Shadow mode: every request where the new service disagreed with the legacy one.
CREATE TABLE IF NOT EXISTS shadow_mismatches (
    id            bigserial PRIMARY KEY,
    video_id      text        NOT NULL,
    as_of         timestamptz NOT NULL,
    legacy_status integer     NOT NULL,
    new_status    integer     NOT NULL,
    legacy_body   jsonb,
    new_body      jsonb,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS shadow_checks (
    day      date   PRIMARY KEY DEFAULT current_date,
    checked  bigint NOT NULL DEFAULT 0,
    mismatch bigint NOT NULL DEFAULT 0,  -- unexpected differences: block the rollout
    known    bigint NOT NULL DEFAULT 0   -- documented differences (legacy 500 -> new 422)
);
