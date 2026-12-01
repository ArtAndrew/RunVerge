// SPDX-License-Identifier: Elastic-2.0
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"

	"agentplatform.local/platform/internal/domain"
	"agentplatform.local/platform/internal/storage"
	"io"
	"net/http"
	"time"
)

func requireComposeLocalModel(ctx context.Context) error {
	unavailable := errors.New("local model is unavailable in this container; run install-model through a worker with the organization local-model Compose file")
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, "http://127.0.0.1:11434/v1/models", nil)
	if err != nil {
		return unavailable
	}
	transport := &http.Transport{MaxResponseHeaderBytes: 16 << 10}
	defer transport.CloseIdleConnections()
	client := &http.Client{
		Transport: transport, Timeout: 4 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	response, err := client.Do(req)
	if err != nil {
		return unavailable
	}
	defer response.Body.Close()
	const limit = 64 << 10
	body, err := io.ReadAll(io.LimitReader(response.Body, limit+1))
	if err != nil || len(body) > limit || response.StatusCode != http.StatusOK {
		return unavailable
	}
	var catalogue struct {
		Data []struct {
			ID string `json:"id"`
		} `json:"data"`
	}
	if json.Unmarshal(body, &catalogue) != nil || len(catalogue.Data) != 1 || catalogue.Data[0].ID != pilotModel {
		return unavailable
	}
	return nil
}

// Register only the operator-approved local endpoint and key purpose. Tenant
// administrators select templates through the ordinary configuration plan.
func installComposeOutputPresets(ctx context.Context, store *storage.Store, base domain.ModelConnection) error {
	purpose, err := store.InstallCredentialPurposeProfile(ctx, domain.CredentialPurposeProfile{
		ID: "compose_local_inference", Version: 1, OrganizationID: base.OrganizationID, Active: true,
		Kind: "model", EndpointDigest: storage.Hash([]byte(base.Endpoint)), CredentialEnvironment: base.CredentialEnvironment,
	})
	if err != nil || !purpose.Active {
		return errors.New("could not enroll the local model credential purpose")
	}
	for _, limit := range []int{256, 1024} {
		model := base
		model.MaxOutputTokens = limit
		model.CredentialEnvironment = ""
		if limit > 256 {
			model.TimeoutMilliseconds = 300000
		}
		destination, err := store.InstallConfigurationDestination(ctx, domain.ConfigurationDestinationProfile{
			PreservePendingModelTasks: true,
			Destination: domain.ConfigurationDestination{
				ID: fmt.Sprintf("compose_local_output_%d", limit), OrganizationID: base.OrganizationID,
				Version: 1, Kind: "model", TargetID: base.ID, Name: fmt.Sprintf("Qwen · %d tokens", limit),
				CredentialPurposeID: purpose.ID, CredentialPurposeVersion: purpose.Version,
				Model: base.Model, RequiresApproval: true, Active: true,
			}, Model: &model,
		})
		if err != nil || !destination.Destination.Active {
			return errors.New("could not enroll the local model response limits")
		}
	}
	return nil
}
