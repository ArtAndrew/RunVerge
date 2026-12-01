// SPDX-License-Identifier: Elastic-2.0
package main

import (
	"context"
	"errors"
	"flag"
	"os"
	"regexp"

	"agentplatform.local/platform/internal/httpapi"
	"agentplatform.local/platform/internal/storage"
)

var githubCIServiceID = regexp.MustCompile(`^svc_[a-f0-9]{32}$`)
var githubCIServiceKeyID = regexp.MustCompile(`^key_[a-f0-9]{32}$`)

func runGitHubCIIntakeKey(ctx context.Context, s *storage.Store, args []string) error {
	f := flag.NewFlagSet("github-ci-intake-key", flag.ContinueOnError)
	principal := f.String("principal", "", "service account for this receiver")
	key := f.String("key", "", "key ID expected in the mounted receiver configuration")
	digest := f.String("config-sha256", "", "SHA-256 of the exact mounted receiver file")
	retire := f.String("retire", "", "previous key to revoke after confirming replacement")
	source := f.String("source", "", "named receiver to verify or rotate")
	if err := f.Parse(args); err != nil {
		return err
	}
	if f.NArg() != 0 || !githubCIServiceID.MatchString(*principal) || !githubCIServiceKeyID.MatchString(*key) ||
		(*retire != "" && !githubCIServiceKeyID.MatchString(*retire)) ||
		(*source != "" && !httpapi.ValidGitHubCISourceName(*source)) {
		return errors.New("select an exact service account, mounted key and optional previous key")
	}
	profiles, digests, err := loadGitHubCIProfiles(os.Getenv("RUNVERGE_GITHUB_CI_CONFIG"), os.Getenv("RUNVERGE_GITHUB_CI_SOURCES"))
	if mountedDigest, ok := digests[*source]; err != nil || !ok || mountedDigest != *digest {
		return errors.New("the running API container does not have the expected private receiver file")
	}
	config := profiles.Sources[*source]
	if *source == "" {
		config = *profiles.Default
	}
	if *retire == "" {
		err = s.CheckServiceKeyReference(ctx, config.OrganizationID, *principal, *key, config.ServiceToken)
	} else {
		err = s.RetireReplacedServiceKey(ctx, config.OrganizationID, *principal, *retire, *key, config.ServiceToken)
	}
	if err != nil {
		return errors.New("could not confirm the GitHub CI intake key transition for this service account")
	}
	return nil
}
