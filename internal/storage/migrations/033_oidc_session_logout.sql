-- SPDX-License-Identifier: Elastic-2.0
CREATE TABLE oidc_browser_session_bindings (
 token_hash text PRIMARY KEY REFERENCES browser_sessions(token_hash) ON DELETE CASCADE,
 client_id text NOT NULL CHECK(octet_length(client_id) BETWEEN 1 AND 512),
 session_digest text NOT NULL CHECK(session_digest ~ '^[a-f0-9]{64}$')
);
CREATE INDEX oidc_browser_session_provider ON oidc_browser_session_bindings(client_id,session_digest);

CREATE TABLE oidc_session_revocations (
 issuer_digest text NOT NULL CHECK(issuer_digest ~ '^[a-f0-9]{64}$'),
 client_id text NOT NULL CHECK(octet_length(client_id) BETWEEN 1 AND 512),
 session_digest text NOT NULL CHECK(session_digest ~ '^[a-f0-9]{64}$'),
 subject text NOT NULL CHECK(octet_length(subject)<=255),
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(issuer_digest,client_id,session_digest,subject)
);
CREATE INDEX oidc_session_revocations_age ON oidc_session_revocations(recorded_at);
REVOKE ALL ON oidc_browser_session_bindings,oidc_session_revocations FROM PUBLIC;

CREATE TRIGGER recovery_runtime_write BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON oidc_browser_session_bindings
 FOR EACH STATEMENT EXECUTE FUNCTION runtime_recovery_write_guard();
CREATE TRIGGER recovery_runtime_write BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON oidc_session_revocations
 FOR EACH STATEMENT EXECUTE FUNCTION runtime_recovery_write_guard();
