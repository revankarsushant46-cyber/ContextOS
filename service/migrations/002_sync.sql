-- Tenant-isolated device enrollment and client-encrypted workspace manifests.
-- Ciphertext is opaque to the database; plaintext paths, URLs and secrets stay client-side.
SET LOCAL ROLE contextos_owner;

CREATE TABLE catalog.devices (
    tenant uuid NOT NULL DEFAULT catalog.identity(),
    device_id uuid NOT NULL,
    label text NOT NULL CHECK (char_length(label) BETWEEN 1 AND 80),
    platform text NOT NULL CHECK (platform IN ('windows', 'macos', 'linux', 'other')),
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    PRIMARY KEY (tenant, device_id)
);
CREATE INDEX devices_active ON catalog.devices (tenant, created_at DESC) WHERE revoked_at IS NULL;
ALTER TABLE catalog.devices ENABLE ROW LEVEL SECURITY;
ALTER TABLE catalog.devices FORCE ROW LEVEL SECURITY;
CREATE POLICY isolated_devices ON catalog.devices TO contextos_api
    USING (tenant = (SELECT catalog.identity()))
    WITH CHECK (tenant = (SELECT catalog.identity()));
GRANT SELECT (device_id, label, platform, created_at, revoked_at),
    INSERT (device_id, label, platform),
    UPDATE (revoked_at) ON catalog.devices TO contextos_api;

CREATE TABLE catalog.manifests (
    tenant uuid NOT NULL DEFAULT catalog.identity(),
    workspace uuid NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    salt text NOT NULL CHECK (char_length(salt) BETWEEN 16 AND 64),
    ciphertext text NOT NULL CHECK (char_length(ciphertext) BETWEEN 16 AND 1572864),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant, workspace)
);
CREATE INDEX manifests_recent ON catalog.manifests (tenant, updated_at DESC);
ALTER TABLE catalog.manifests ENABLE ROW LEVEL SECURITY;
ALTER TABLE catalog.manifests FORCE ROW LEVEL SECURITY;
CREATE POLICY isolated_manifests ON catalog.manifests TO contextos_api
    USING (tenant = (SELECT catalog.identity()))
    WITH CHECK (tenant = (SELECT catalog.identity()));
GRANT SELECT (workspace, version, salt, ciphertext, sha256, updated_at),
    INSERT (workspace, version, salt, ciphertext, sha256),
    UPDATE (version, salt, ciphertext, sha256, updated_at) ON catalog.manifests TO contextos_api;

RESET ROLE;
