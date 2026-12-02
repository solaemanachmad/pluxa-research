-- Additive orchestration schema. Apply only through a reviewed migration.
CREATE TABLE IF NOT EXISTS compute_jobs (
    id text PRIMARY KEY,
    project text NOT NULL,
    specification jsonb NOT NULL,
    state text NOT NULL DEFAULT 'draft'
        CHECK (state IN ('draft','approved','queued','dispatching','running','collecting','completed','failed','cancelled','reconcile')),
    provider text,
    execution text,
    lease_owner text,
    lease_until timestamptz,
    fence bigint NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    result jsonb
);
CREATE INDEX IF NOT EXISTS compute_jobs_queue
    ON compute_jobs (created_at, id) WHERE state = 'queued';
CREATE INDEX IF NOT EXISTS compute_jobs_lease
    ON compute_jobs (lease_until) WHERE state IN ('dispatching','running','collecting');
CREATE TABLE IF NOT EXISTS compute_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id text NOT NULL REFERENCES compute_jobs(id),
    state text NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
