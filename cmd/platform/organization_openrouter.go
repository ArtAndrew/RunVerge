// SPDX-License-Identifier: Elastic-2.0
package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"

	"agentplatform.local/platform/internal/storage"
)

func runOrganizationOpenRouter(ctx context.Context, store *storage.Store, args []string, out io.Writer) error {
	if len(args) == 0 || (args[0] != "check" && args[0] != "install") {
		return errors.New("choose organization-openrouter check or install")
	}
	var owner storage.Bootstrap
	err := withPilotDirectory("/state", false, func(root *os.Root, _ *os.File) error {
		return readBootstrapJSON(root, "bootstrap.json", &owner)
	})
	if err != nil || owner.OrganizationID == "" {
		return errors.New("the private organization bootstrap record is unavailable")
	}
	profile, _, err := preparedModel(args[1:], owner.OrganizationID)
	if err != nil {
		return err
	}
	if args[0] == "install" {
		installed, err := store.InstallModelConnection(ctx, profile)
		if err != nil {
			return errors.New("model installation rejected; verify the connection version and pricing")
		}
		if !installed.Active {
			return errors.New("the selected version has been retired")
		}
	}
	return json.NewEncoder(out).Encode(map[string]any{"organization_id": profile.OrganizationID, "id": profile.ID,
		"version": profile.Version, "model": profile.Model, "installed": args[0] == "install"})
}
