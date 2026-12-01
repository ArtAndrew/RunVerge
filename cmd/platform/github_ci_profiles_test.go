// SPDX-License-Identifier: Elastic-2.0
package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"agentplatform.local/platform/internal/httpapi"
	"agentplatform.local/platform/internal/storage"
)

func TestGitHubCIProfilesPreserveLegacyAndIsolateNamedFiles(t *testing.T) {
	base := t.TempDir()
	sources := filepath.Join(base, "receivers")
	if err := os.Mkdir(sources, 0755); err != nil {
		t.Fatal(err)
	}
	legacy := httpapi.GitHubCIConfig{
		OrganizationID: "org_team", ServiceToken: "aps_" + strings.Repeat("a", 43),
		WebhookSecret: strings.Repeat("a", 64), Repository: "example/legacy",
		RepositoryID: 10, WorkflowID: 20, Branch: "main", AgentID: "agt_agent",
		AgentVersion: 1, BudgetMicroUSD: 100, MaxPerHour: 5,
	}
	named := legacy
	named.Repository, named.RepositoryID = "example/billing", 11
	named.ServiceToken, named.WebhookSecret = "aps_"+strings.Repeat("b", 43), strings.Repeat("b", 64)
	defaultFile, billingFile := filepath.Join(base, "receiver.json"), filepath.Join(sources, "billing.json")
	writeProfile := func(filename string, config httpapi.GitHubCIConfig) []byte {
		t.Helper()
		raw, err := json.Marshal(config)
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filename, raw, 0600); err != nil {
			t.Fatal(err)
		}
		return raw
	}
	defaultRaw, namedRaw := writeProfile(defaultFile, legacy), writeProfile(billingFile, named)
	profiles, digests, err := loadGitHubCIProfiles(defaultFile, sources)
	if err != nil || profiles.Default == nil || *profiles.Default != legacy || profiles.Sources["billing"] != named ||
		digests[""] != storage.Hash(defaultRaw) || digests["billing"] != storage.Hash(namedRaw) {
		t.Fatal("named receiver changed the legacy binding or digest")
	}

	for label, modify := range map[string]func(*httpapi.GitHubCIConfig){
		"shared signing secret": func(c *httpapi.GitHubCIConfig) { c.WebhookSecret = legacy.WebhookSecret },
		"shared intake key":     func(c *httpapi.GitHubCIConfig) { c.ServiceToken = legacy.ServiceToken },
		"conflicting quota":     func(c *httpapi.GitHubCIConfig) { c.MaxPerHour++ },
		"duplicate scope":       func(c *httpapi.GitHubCIConfig) { c.RepositoryID = legacy.RepositoryID },
	} {
		t.Run(label, func(t *testing.T) {
			config := named
			modify(&config)
			writeProfile(billingFile, config)
			if _, _, err := loadGitHubCIProfiles(defaultFile, sources); err == nil {
				t.Fatal("conflicting receiver profile accepted")
			}
		})
	}

	if err := os.Remove(billingFile); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(defaultFile, billingFile); err != nil {
		t.Fatal(err)
	}
	if _, _, err := loadGitHubCIProfiles("", sources); err == nil {
		t.Fatal("named receiver accepted a linked file outside the receiver directory")
	}
}
