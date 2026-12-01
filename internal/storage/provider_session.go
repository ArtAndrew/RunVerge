// SPDX-License-Identifier: Elastic-2.0
package storage

import (
	"context"

	oidcidentity "agentplatform.local/platform/internal/identity"
	"github.com/jackc/pgx/v5"
)

// A provider logout and a login or rotation for its session serialize before
// inspecting or modifying any browser credentials. Different sessions have
// independent locks. The runtime recovery gate has already been acquired.
func lockProviderSession(ctx context.Context, tx pgx.Tx, issuer, client, digest string) error {
	_, err := tx.Exec(ctx, `SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
 pg_catalog.jsonb_build_array(current_schema(),$1::text,$2::text,$3::text)::text,841932081))`, issuer, client, digest)
	return err
}

func checkProviderSessionLogin(ctx context.Context, tx pgx.Tx, session oidcidentity.BrowserSession) error {
	if session.OIDCSessionDigest == "" {
		return nil
	}
	if err := lockProviderSession(ctx, tx, session.Issuer, session.OIDCClientID, session.OIDCSessionDigest); err != nil {
		return err
	}
	var revoked bool
	err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM oidc_session_revocations
 WHERE issuer_digest=$1 AND client_id=$2 AND session_digest=$3 AND subject IN ('',$4))`,
		Hash([]byte(session.Issuer)), session.OIDCClientID, session.OIDCSessionDigest, session.Subject).Scan(&revoked)
	if err != nil {
		return err
	}
	if revoked {
		return oidcidentity.ErrSessionInvalid
	}
	return nil
}

func (s *Store) RevokeProviderSession(ctx context.Context, event oidcidentity.ProviderSessionLogout) error {
	if !validText(event.Issuer, 2048) || !validText(event.ClientID, 512) || !validDigest(event.SessionDigest) ||
		(event.Subject != "" && !validText(event.Subject, 255)) {
		return oidcidentity.ErrSessionInvalid
	}
	tx, err := s.beginRuntime(ctx)
	if err != nil {
		return oidcidentity.ErrLoginStoreUnavailable
	}
	defer tx.Rollback(ctx)
	if err := lockProviderSession(ctx, tx, event.Issuer, event.ClientID, event.SessionDigest); err != nil {
		return oidcidentity.ErrLoginStoreUnavailable
	}
	args := []any{event.Issuer, event.ClientID, event.SessionDigest, event.Subject}
	if _, err = tx.Exec(ctx, `INSERT INTO oidc_session_revocations(issuer_digest,client_id,session_digest,subject) VALUES($1,$2,$3,$4)
 ON CONFLICT(issuer_digest,client_id,session_digest,subject) DO UPDATE SET recorded_at=EXCLUDED.recorded_at`,
		Hash([]byte(event.Issuer)), event.ClientID, event.SessionDigest, event.Subject); err != nil {
		return oidcidentity.ErrLoginStoreUnavailable
	}
	if _, err = tx.Exec(ctx, `UPDATE browser_sessions s SET revoked=true FROM oidc_browser_session_bindings b
 WHERE s.token_hash=b.token_hash AND s.issuer=$1 AND b.client_id=$2 AND b.session_digest=$3
 AND ($4='' OR s.subject=$4) AND NOT s.revoked AND s.expires_at>clock_timestamp()
 AND NOT recovery_is_historical('browser_sessions',jsonb_build_array(s.token_hash))`, args...); err != nil {
		return oidcidentity.ErrLoginStoreUnavailable
	}
	// A local session lasts at most 24 hours, and a login transaction at most
	// ten minutes. Keep the marker beyond both to reject in-flight logins.
	if _, err = tx.Exec(ctx, `DELETE FROM oidc_session_revocations WHERE ctid IN (
 SELECT ctid FROM oidc_session_revocations WHERE recorded_at<clock_timestamp()-interval '25 hours'
 ORDER BY recorded_at LIMIT 128 FOR UPDATE SKIP LOCKED)`); err != nil {
		return oidcidentity.ErrLoginStoreUnavailable
	}
	return loginStoreError(tx.Commit(ctx))
}
