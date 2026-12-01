// SPDX-License-Identifier: Elastic-2.0
// Package documentkey handles bearer tokens for explicitly registered document reads.
package documentkey

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"

	"agentplatform.local/platform/internal/domain"
)

const Directory = "/state"
const Prefix = "document-key-v1:"
const maxBytes = 4096

var unavailable = errors.New("private document token unavailable")
var referencePattern = regexp.MustCompile("^document-key-v1:[0-9a-f]{64}$")
var bearerPattern = regexp.MustCompile(`^[A-Za-z0-9._~+/-]+=*$`)

func ValidReference(ref string) bool { return referencePattern.MatchString(ref) }

func Reference(c domain.ToolConnection) string {
	c.CredentialEnvironment = ""
	schema := sha256.Sum256([]byte(c.Tool.InputSchemaJSON))
	c.Tool.InputSchemaDigest = hex.EncodeToString(schema[:])
	return Prefix + domain.ToolConnectionDigest(c)
}

func Matches(c domain.ToolConnection) bool {
	return c.Transport == "mcp_https" && c.ResultContract == domain.ToolResultContractMCPReadTextV1 &&
		c.Tool.Effect == "read" && !c.Tool.AutomationAllowed && c.CredentialEnvironment == Reference(c)
}

func filename(directory, ref string) (string, error) {
	if !ValidReference(ref) {
		return "", unavailable
	}
	dir, err := os.Lstat(directory)
	if err != nil || !dir.IsDir() || dir.Mode().Perm()&0077 != 0 || dir.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		return "", unavailable
	}
	return filepath.Join(directory, "document-"+strings.TrimPrefix(ref, Prefix)), nil
}

func token(in io.Reader) ([]byte, error) {
	raw, err := io.ReadAll(io.LimitReader(in, maxBytes+3))
	if err != nil || len(raw) > maxBytes+2 {
		return nil, unavailable
	}
	if bytes.HasSuffix(raw, []byte("\n")) {
		raw = bytes.TrimSuffix(raw[:len(raw)-1], []byte("\r"))
	}
	if len(raw) > maxBytes || !bearerPattern.Match(raw) {
		return nil, unavailable
	}
	return raw, nil
}

func Read(directory string, c domain.ToolConnection) (string, error) {
	if !Matches(c) {
		return "", unavailable
	}
	path, err := filename(directory, c.CredentialEnvironment)
	if err != nil {
		return "", err
	}
	file, err := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return "", unavailable
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm() != 0600 || info.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		return "", unavailable
	}
	data, err := token(file)
	return string(data), err
}

// Replace publishes a complete file. Readers of an in-flight call finish with
// their existing token, subsequent calls see the new one without a restart.
func Replace(directory, ref string, in io.Reader) error {
	path, err := filename(directory, ref)
	if err != nil {
		return err
	}
	data, err := token(in)
	if err != nil {
		return err
	}
	temp, err := os.CreateTemp(directory, ".pending-document-")
	if err != nil {
		return unavailable
	}
	defer os.Remove(temp.Name())
	_, err = temp.Write(data)
	if err == nil {
		err = temp.Sync()
	}
	if closeErr := temp.Close(); err != nil || closeErr != nil {
		return unavailable
	}
	if err = os.Rename(temp.Name(), path); err != nil {
		return unavailable
	}
	dir, err := os.Open(directory)
	if err != nil {
		return unavailable
	}
	defer dir.Close()
	return dir.Sync()
}
