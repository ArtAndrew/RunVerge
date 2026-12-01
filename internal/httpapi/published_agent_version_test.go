// SPDX-License-Identifier: Elastic-2.0
package httpapi

import (
	"encoding/json"
	"net/http"
	"testing"

	"agentplatform.local/platform/internal/domain"
)

func TestPublishedAgentVersionHTTP(t *testing.T) {
	f := independentBrowserAPI(t)
	_, raw := f.request("POST", "/api/v1/agents", `{"name":"Procurement","instructions":"Compare terms"}`, nil, 201)
	var result struct{ Data domain.Agent }
	if err := json.Unmarshal(raw, &result); err != nil || result.Data.ID == "" {
		t.Fatal("could not read the new agent")
	}
	agentID := result.Data.ID
	base := "/api/v1/agents/" + agentID
	f.request("GET", base+"/versions/1", "", nil, 404)
	f.request("POST", base+"/publish", `{"expected_version":1}`, nil, 200)
	_, raw = f.request("GET", base+"/versions/1", "", nil, 200)
	if err := json.Unmarshal(raw, &result); err != nil || !result.Data.Published ||
		result.Data.ID != agentID || result.Data.Version != 1 || result.Data.OrganizationID != f.bootstrap.OrganizationID {
		t.Fatal("unexpected agent returned for the shared link")
	}
	f.request("GET", base+"/versions/2", "", nil, 404)
	f.request("GET", base+"/versions/2147483648", "", nil, 400)
	f.request("GET", base+"/versions/1", "", func(r *http.Request) {
		r.Header.Del("Cookie")
		r.Header.Set("Authorization", "Bearer "+f.other.Token)
		r.Header.Set("X-Organization-ID", f.other.OrganizationID)
	}, 404)
}
