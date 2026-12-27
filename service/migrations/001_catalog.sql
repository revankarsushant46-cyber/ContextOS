-- Run as the dedicated database's provisioning administrator, never as the API.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA private AUTHORIZATION contextos_owner;
CREATE SCHEMA catalog AUTHORIZATION contextos_owner;
SET LOCAL ROLE contextos_owner;
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE TABLE private.access_keys (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    tenant uuid NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz
);

-- Only this function can resolve a request's token digest. No client tenant IDs.
CREATE FUNCTION catalog.identity() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT tenant FROM private.access_keys
    WHERE digest = current_setting('contextos.digest', true)
      AND revoked_at IS NULL AND expires_at > statement_timestamp()
$$;
REVOKE ALL ON FUNCTION catalog.identity() FROM PUBLIC;

CREATE TABLE catalog.snapshots (
    tenant uuid NOT NULL DEFAULT catalog.identity(),
    workspace uuid NOT NULL,
    saved_at timestamptz NOT NULL,
    resources integer NOT NULL CHECK (resources BETWEEN 0 AND 10000),
    offline integer NOT NULL CHECK (offline BETWEEN 0 AND resources),
    PRIMARY KEY (tenant, workspace, saved_at)
);
CREATE INDEX snapshots_recent ON catalog.snapshots (tenant, saved_at DESC);
ALTER TABLE catalog.snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE catalog.snapshots FORCE ROW LEVEL SECURITY;
CREATE POLICY isolated ON catalog.snapshots TO contextos_api
    USING (tenant = (SELECT catalog.identity()))
    WITH CHECK (tenant = (SELECT catalog.identity()));
GRANT USAGE ON SCHEMA catalog TO contextos_api;
GRANT EXECUTE ON FUNCTION catalog.identity() TO contextos_api;
GRANT SELECT (workspace, saved_at, resources, offline),
    INSERT (workspace, saved_at, resources, offline) ON catalog.snapshots TO contextos_api;
RESET ROLE;
