// SPDX-License-Identifier: Elastic-2.0
package identity

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"net/url"
	"time"
)

const BackchannelLogoutPath = "/auth/oidc/backchannel-logout"
const logoutEvent = "http://schemas.openid.net/event/backchannel-logout"
const maxLogoutFormBytes = 32 << 10

func providerSessionDigest(sid string) string {
	return loginHash("oidc-provider-session-v1\x00" + sid)
}

func (v *Verifier) verifyLogoutToken(ctx context.Context, raw string) (ProviderSessionLogout, error) {
	var result ProviderSessionLogout
	token, err := v.verifySigned(ctx, raw)
	if err != nil {
		return result, err
	}
	var present map[string]json.RawMessage
	if token.Claims(&present) != nil || !noClaimAliases(present, "iss", "aud", "sub", "sid", "iat", "exp", "nbf", "jti", "nonce", "events", "azp") {
		return result, ErrInvalidToken
	}
	if _, hasNonce := present["nonce"]; hasNonce || len(token.Audience) != 1 || token.Audience[0] != v.clientID {
		return result, ErrInvalidToken
	}
	var claims struct {
		SessionID string                     `json:"sid"`
		JWTID     string                     `json:"jti"`
		IssuedAt  *int64                     `json:"iat"`
		ExpiresAt *int64                     `json:"exp"`
		NotBefore *int64                     `json:"nbf"`
		Events    map[string]json.RawMessage `json:"events"`
		Party     string                     `json:"azp"`
	}
	if token.Claims(&claims) != nil || claims.IssuedAt == nil || claims.ExpiresAt == nil ||
		!validText(claims.SessionID, 255, true) || !validText(claims.JWTID, 255, true) {
		return result, ErrInvalidToken
	}
	var event map[string]json.RawMessage
	if json.Unmarshal(claims.Events[logoutEvent], &event) != nil || event == nil {
		return result, ErrInvalidToken
	}
	if _, ok := present["sub"]; ok && !validText(token.Subject, 255, true) {
		return result, ErrInvalidToken
	}
	if _, ok := present["azp"]; ok && claims.Party != v.clientID {
		return result, ErrInvalidToken
	}
	now := time.Now()
	if *claims.ExpiresAt <= *claims.IssuedAt || token.IssuedAt.Before(now.Add(-5*time.Minute)) ||
		token.IssuedAt.After(now.Add(time.Minute)) || !now.Before(token.Expiry) {
		return result, ErrInvalidToken
	}
	if _, ok := present["nbf"]; ok && (claims.NotBefore == nil || *claims.NotBefore > *claims.ExpiresAt ||
		time.Unix(*claims.NotBefore, 0).After(now.Add(time.Minute))) {
		return result, ErrInvalidToken
	}
	return ProviderSessionLogout{Issuer: token.Issuer, ClientID: v.clientID, SessionDigest: providerSessionDigest(claims.SessionID), Subject: token.Subject}, nil
}

func (s *LoginService) handleBackchannelLogout(w http.ResponseWriter, r *http.Request) {
	if !s.backchannelLogout {
		loginError(w, http.StatusNotFound, "not_found")
		return
	}
	if !s.checkEndpoint(w, r, http.MethodPost, BackchannelLogoutPath, false) {
		return
	}
	contentType := r.Header.Values("Content-Type")
	if len(contentType) != 1 || r.Body == nil || r.ContentLength > maxLogoutFormBytes {
		loginError(w, 400, "invalid_request")
		return
	}
	media, _, err := mime.ParseMediaType(contentType[0])
	if err != nil || media != "application/x-www-form-urlencoded" {
		loginError(w, 400, "invalid_request")
		return
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxLogoutFormBytes))
	if err != nil {
		loginError(w, 400, "invalid_request")
		return
	}
	form, err := url.ParseQuery(string(body))
	values := form["logout_token"]
	if err != nil || len(values) != 1 {
		loginError(w, 400, "invalid_request")
		return
	}
	event, err := s.verifier.verifyLogoutToken(r.Context(), values[0])
	if errors.Is(err, ErrProviderUnavailable) {
		loginError(w, 503, "unavailable")
		return
	}
	if err != nil {
		loginError(w, 400, "logout_rejected")
		return
	}
	if err := s.store.RevokeProviderSession(r.Context(), event); err != nil {
		loginError(w, 503, "unavailable")
		return
	}
	w.WriteHeader(http.StatusOK)
}
