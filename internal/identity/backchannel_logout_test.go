// SPDX-License-Identifier: Elastic-2.0
package identity_test

import (
	"encoding/json"
	"net/http"
	"net/url"
	"strings"
	"testing"
	"time"

	"agentplatform.local/platform/internal/identity"
	"github.com/go-jose/go-jose/v4"
)

func TestProviderLogoutRevokesOnlySignedSession(t *testing.T) {
	e := newLoginEnvironment(t, func(c *identity.LoginConfig, _ *loginIssuer) {
		c.BackchannelLogout = true
	})
	login := func(sid string) *http.Client {
		t.Helper()
		e.issuer.mu.Lock()
		e.issuer.sessionID = sid
		e.issuer.mu.Unlock()
		browser := e.browser(t)
		callback, _ := e.prepare(t, browser)
		response := e.finish(t, browser, callback)
		expectLoginStatus(t, response, http.StatusSeeOther)
		loginBody(t, response)
		return browser
	}
	first := login("provider-session-one")
	second := login("provider-session-two")

	now := time.Now().Unix()
	claims := map[string]any{
		"iss": e.issuer.server.URL, "aud": fixtureClientID, "sid": "provider-session-one",
		"sub": "stable-employee", "iat": now, "exp": now + 300, "jti": "logout-event",
		"events": map[string]any{"http://schemas.openid.net/event/backchannel-logout": map[string]any{}},
	}
	signer, err := jose.NewSigner(jose.SigningKey{Algorithm: jose.RS256, Key: e.issuer.key},
		(&jose.SignerOptions{}).WithHeader("kid", "login-fixture").WithType("logout+jwt"))
	if err != nil {
		t.Fatal(err)
	}
	send := func(expected int) {
		t.Helper()
		body, err := json.Marshal(claims)
		if err != nil {
			t.Fatal(err)
		}
		token, err := signer.Sign(body)
		if err != nil {
			t.Fatal(err)
		}
		raw, err := token.CompactSerialize()
		if err != nil {
			t.Fatal(err)
		}
		form := url.Values{"logout_token": {raw}}.Encode()
		response, err := e.browser(t).Post(e.origin+identity.BackchannelLogoutPath,
			"application/x-www-form-urlencoded", strings.NewReader(form))
		if err != nil {
			t.Fatal("fixture logout request failed")
		}
		expectLoginStatus(t, response, expected)
		loginBody(t, response)
	}
	claims["nonce"] = nil
	send(http.StatusBadRequest)
	delete(claims, "nonce")
	claims["aud"] = "another-client"
	send(http.StatusBadRequest)
	claims["aud"] = fixtureClientID
	claims["sub"] = "another-employee"
	send(http.StatusOK)
	e.session(t, first)

	claims["sub"] = "stable-employee"
	send(http.StatusOK)
	send(http.StatusOK)
	response := e.request(t, first, http.MethodGet, identity.SessionPath, "")
	expectLoginStatus(t, response, http.StatusUnauthorized)
	loginBody(t, response)
	e.session(t, second)
}
