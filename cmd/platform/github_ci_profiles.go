// SPDX-License-Identifier: Elastic-2.0
package main

import (
	"errors"
	"io"
	"os"
	"strings"

	"agentplatform.local/platform/internal/httpapi"
	"agentplatform.local/platform/internal/storage"
)

const maxGitHubCISourceBytes = 16 << 10

func loadGitHubCIProfiles(defaultFile, sourceDirectory string) (httpapi.GitHubCIProfiles, map[string]string, error) {
	var profiles httpapi.GitHubCIProfiles
	digests := make(map[string]string)
	invalid := errors.New("invalid private GitHub CI configuration")
	if defaultFile != "" {
		raw, err := readPrivateFile(defaultFile, 1<<20)
		var config httpapi.GitHubCIConfig
		if err != nil || decodePrivateJSON(raw, &config) != nil {
			return profiles, nil, invalid
		}
		profiles.Default = &config
		digests[""] = storage.Hash(raw)
	}
	if sourceDirectory != "" {
		sources, err := readGitHubCISources(sourceDirectory, digests)
		if err != nil {
			return profiles, nil, invalid
		}
		profiles.Sources = sources
	}
	if profiles.Validate() != nil {
		return profiles, nil, invalid
	}
	return profiles, digests, nil
}

func readGitHubCISources(directory string, digests map[string]string) (map[string]httpapi.GitHubCIConfig, error) {
	invalid := errors.New("invalid private GitHub CI source directory")
	before, err := os.Lstat(directory)
	if err != nil || !before.IsDir() || before.Mode().Perm()&0022 != 0 {
		return nil, invalid
	}
	root, err := os.OpenRoot(directory)
	if err != nil {
		return nil, invalid
	}
	defer root.Close()
	dir, err := root.Open(".")
	if err != nil {
		return nil, invalid
	}
	defer dir.Close()
	after, err := dir.Stat()
	if err != nil || !os.SameFile(before, after) {
		return nil, invalid
	}
	entries, err := dir.ReadDir(httpapi.MaxGitHubCISources + 1)
	if (err != nil && err != io.EOF) || len(entries) > httpapi.MaxGitHubCISources {
		return nil, invalid
	}
	sources := make(map[string]httpapi.GitHubCIConfig, len(entries))
	for _, entry := range entries {
		filename := entry.Name()
		name, jsonFile := strings.CutSuffix(filename, ".json")
		if !jsonFile || !httpapi.ValidGitHubCISourceName(name) {
			return nil, invalid
		}
		raw, err := readPrivateFileAt(filename, maxGitHubCISourceBytes, root.Lstat, root.Open)
		var config httpapi.GitHubCIConfig
		if err != nil || decodePrivateJSON(raw, &config) != nil {
			return nil, invalid
		}
		sources[name] = config
		digests[name] = storage.Hash(raw)
	}
	return sources, nil
}
