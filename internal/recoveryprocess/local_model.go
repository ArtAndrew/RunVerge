// SPDX-License-Identifier: Elastic-2.0
package recoveryprocess

import (
	"context"
	"slices"
	"strings"
)

const localModelImage = "ghcr.io/ggml-org/llama.cpp:server@sha256:4d2de15a0ffbce704777c64026b40512a71e0bbc0b303a5fe5ea9bf71760dff9"
const localModelFetchImage = "curlimages/curl:8.18.0@sha256:d94d07ba9e7d6de898b6d96c1a072f6f8266c687af78a74f380087a0addf5d17"

func validLocalModelContainer(row inspect, project, service string) bool {
	h := row.HostConfig
	if h.NetworkMode != project+"_default" || h.PublishAllPorts || len(h.PortBindings) != 0 ||
		len(h.Dns)+len(h.DnsOptions)+len(h.DnsSearch)+len(h.ExtraHosts)+len(h.Links) != 0 {
		return false
	}
	for _, entry := range row.Config.Env {
		key, value, valid := strings.Cut(entry, "=")
		if !valid || (value != "" && (key == "DATABASE_URL" || key == "RUNVERGE_APP_VERIFIER" ||
			strings.HasPrefix(key, "POSTGRES_") || strings.HasPrefix(key, "PG"))) {
			return false
		}
	}
	if service == "model-fetch" {
		return row.Config.Image == localModelFetchImage &&
			slices.Equal(row.Config.Entrypoint, []string{"/bin/sh", "/pilot/model.sh"}) &&
			slices.Equal(row.Config.Cmd, []string{"ollama-qwen"})
	}
	return row.Config.Image == localModelImage &&
		slices.Equal(row.Config.Entrypoint, []string{"/app/llama-server"}) &&
		slices.Equal(row.Config.Cmd, []string{
			"--model", "/models/qwen2.5-1.5b-ollama.gguf", "--alias", "qwen2.5-1.5b-instruct",
			"--host", "127.0.0.1", "--port", "11434", "--ctx-size", "4096", "--parallel", "1", "--threads", "2",
		})
}

func localModelVolume(row inspect) string {
	for _, mount := range row.Mounts {
		if mount.Type == "volume" && mount.Destination == "/models" {
			return mount.Name
		}
	}
	return ""
}

// A worker using the supported Compose model shares its network namespace.
// Its database witness still uses the worker's own process and nonce.
func (c *Client) sourceNetworkPeer(ctx context.Context, p Intent, row inspect) (inspect, error) {
	id, shared := strings.CutPrefix(row.HostConfig.NetworkMode, "container:")
	if !shared {
		return row, nil
	}
	for _, item := range p.Containers {
		if item.Service == "model" && item.ID == id {
			model, err := c.container(ctx, id, p.Project)
			if err == nil && identity(model) == item && model.State.Running {
				return model, nil
			}
			break
		}
	}
	return inspect{}, sourceError("local_model_peer")
}
