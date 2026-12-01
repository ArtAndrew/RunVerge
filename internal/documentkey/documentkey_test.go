// SPDX-License-Identifier: Elastic-2.0
package documentkey

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"agentplatform.local/platform/internal/domain"
)

func TestBoundReadAndRotation(t *testing.T) {
	directory := t.TempDir()
	if err := os.Chmod(directory, 0700); err != nil {
		t.Fatal(err)
	}
	c := domain.ToolConnection{Transport: "mcp_https", ResultContract: domain.ToolResultContractMCPReadTextV1, Endpoint: "https://team.example/docs", RemoteTool: "read_document",
		Tool: domain.ToolInfo{OrganizationID: "team", ID: "document", Version: 1, Effect: "read", InputSchemaJSON: "{}"}}
	ref := Reference(c)
	c.CredentialEnvironment = ref
	for _, value := range []string{"old", strings.Repeat("x", 4096), "new"} {
		if err := Replace(directory, ref, strings.NewReader(value+"\r\n")); err != nil {
			t.Fatal(err)
		}
		if got, err := Read(directory, c); err != nil || got != value {
			t.Fatal("valid token unreadable")
		}
	}
	for _, bad := range []string{"", strings.Repeat("x", 4097), "two\nlines", "bad\r"} {
		if err := Replace(directory, ref, strings.NewReader(bad)); err == nil {
			t.Fatal("accepted invalid token")
		}
	}
	if got, err := Read(directory, c); err != nil || got != "new" {
		t.Fatal("invalid update replaced the working token")
	}
	for label, change := range map[string]func(*domain.ToolConnection){
		"endpoint":   func(p *domain.ToolConnection) { p.Endpoint = "https://another.example/docs" },
		"path":       func(p *domain.ToolConnection) { p.Endpoint += "/other" },
		"CA":         func(p *domain.ToolConnection) { p.TrustedCAPEM = "another anchor" },
		"scope":      func(p *domain.ToolConnection) { p.Tool.OrganizationID = "another" },
		"tool":       func(p *domain.ToolConnection) { p.RemoteTool = "other" },
		"version":    func(p *domain.ToolConnection) { p.Tool.Version++ },
		"automation": func(p *domain.ToolConnection) { p.Tool.AutomationAllowed = true },
		"write":      func(p *domain.ToolConnection) { p.Tool.Effect = "write" },
	} {
		changed := c
		change(&changed)
		if got, err := Read(directory, changed); err == nil || got != "" {
			t.Errorf("%s reused a key", label)
		}
	}
	path, err := filename(directory, ref)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.Rename(path, filepath.Join(directory, "elsewhere")); err != nil {
		t.Fatal(err)
	}
	if err = os.Symlink(filepath.Join(directory, "elsewhere"), path); err != nil {
		t.Fatal(err)
	}
	if _, err = Read(directory, c); err == nil {
		t.Fatal("accepted symlink")
	}
}
