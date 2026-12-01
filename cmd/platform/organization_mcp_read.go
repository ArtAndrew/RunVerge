// SPDX-License-Identifier: Elastic-2.0
package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"

	"agentplatform.local/platform/internal/documentkey"
	"agentplatform.local/platform/internal/domain"
	"agentplatform.local/platform/internal/storage"
	"agentplatform.local/platform/internal/toolruntime"
)

// Inputs describe one operator-selected remote read. The dedicated installation
// supplies the organization; the profile cannot select credentials or automation.
type documentSource struct {
	Authentication      string `json:"authentication,omitempty"`
	ID                  string `json:"id"`
	Version             int    `json:"version"`
	Name                string `json:"name"`
	Description         string `json:"description"`
	Destination         string `json:"destination"`
	Provider            string `json:"provider"`
	PriceVersion        string `json:"price_version"`
	MaxCallUSD          string `json:"max_call_usd"`
	Endpoint            string `json:"endpoint"`
	RemoteTool          string `json:"remote_tool"`
	Schema              string `json:"input_schema_json"`
	TrustedCA           string `json:"trusted_ca_pem,omitempty"`
	AllowPrivateNetwork bool   `json:"allow_private_network,omitempty"`
	DistinctApprover    bool   `json:"require_distinct_approver,omitempty"`
}

func documentConnection(in io.Reader, org string) (domain.ToolConnection, error) {
	const limit = 128 << 10
	raw, err := io.ReadAll(io.LimitReader(in, limit+1))
	var source documentSource
	if err != nil || len(raw) > limit || decodePrivateJSON(raw, &source) != nil {
		return domain.ToolConnection{}, errors.New("expected one document source JSON object up to 128 KiB")
	}
	charge, err := parseMicroUSD(source.MaxCallUSD)
	if err != nil || source.MaxCallUSD == "" {
		return domain.ToolConnection{}, errors.New("specify max_call_usd explicitly for this source")
	}
	profile := domain.ToolConnection{
		Tool: domain.ToolInfo{ID: source.ID, OrganizationID: org, Version: source.Version,
			Name: source.Name, Description: source.Description, Destination: source.Destination,
			Provider: source.Provider, PriceVersion: source.PriceVersion, MaxChargeMicroUSD: charge,
			Effect: "read", InputSchemaJSON: source.Schema, RequireDistinctApprover: source.DistinctApprover,
			TimeoutSeconds: 15, MaxInputBytes: 4096, MaxOutputBytes: 65536, Active: true},
		Transport: "mcp_https", ResultContract: domain.ToolResultContractMCPReadTextV1,
		Endpoint: source.Endpoint, RemoteTool: source.RemoteTool, TrustedCAPEM: source.TrustedCA,
		AllowPrivateNetwork: source.AllowPrivateNetwork,
	}
	profile.Tool.InputSchemaDigest = storage.Hash([]byte(source.Schema))
	switch source.Authentication {
	case "":
	case "bearer":
		profile.CredentialEnvironment = documentkey.Reference(profile)
	default:
		return domain.ToolConnection{}, errors.New("unsupported document authentication")
	}
	if err := toolruntime.ValidateConnection(profile); err != nil {
		return domain.ToolConnection{}, errors.New("invalid document source profile")
	}
	return profile, nil
}

func runOrganizationMCPRead(ctx context.Context, store *storage.Store, binding bool, in io.Reader, out io.Writer) error {
	var owner storage.Bootstrap
	err := withPilotDirectory("/state", false, func(root *os.Root, _ *os.File) error {
		return readBootstrapJSON(root, "bootstrap.json", &owner)
	})
	if err != nil || owner.OrganizationID == "" {
		return errors.New("the private organization bootstrap record is unavailable")
	}
	profile, err := documentConnection(in, owner.OrganizationID)
	if err != nil {
		return err
	}
	if binding {
		if !documentkey.Matches(profile) {
			return errors.New("select bearer authentication for this source")
		}
		return json.NewEncoder(out).Encode(map[string]any{"organization_id": profile.Tool.OrganizationID, "id": profile.Tool.ID, "version": profile.Tool.Version, "credential_ref": profile.CredentialEnvironment})
	}
	installed, err := store.InstallToolConnection(ctx, profile)
	if err != nil {
		return errors.New("document source rejected; check the endpoint, tool schema, price and immutable version")
	}
	if !installed.Tool.Active {
		return errors.New("the selected document source version is retired")
	}
	return json.NewEncoder(out).Encode(map[string]any{"organization_id": installed.Tool.OrganizationID, "id": installed.Tool.ID, "version": installed.Tool.Version})
}
