# SPDX-License-Identifier: Elastic-2.0
FROM node:24.21.0-bookworm-slim@sha256:d6aa754f16b3197301076f047b5def2f02ea1dbbc2ca920407d46d7ec7f87b20 AS web-dependencies
WORKDIR /deps/web
COPY web/package.json web/pnpm-lock.yaml ./
RUN npm install --global pnpm@10.34.9 && pnpm install --frozen-lockfile --ignore-scripts

FROM golang:1.27.3-bookworm@sha256:df4bb0305771186a85d0fd3a40f5c5da9af97ac8053d391ffce2c070817a20c6 AS go-dependencies
RUN apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /src/runverge
COPY go.mod go.sum ./
ENV GOMODCACHE=/work/go-mod GOCACHE=/work/go-cache GOTOOLCHAIN=local GOENV=off GOWORK=off
RUN go mod download

FROM go-dependencies AS build
COPY --from=web-dependencies /usr/local/bin/node /usr/local/bin/node
COPY . .
COPY --from=web-dependencies /deps/web/node_modules ./web/node_modules
RUN go test -mod=readonly ./cmd/healthcheck
RUN go test -mod=readonly ./cmd/platform -run '^Test(ContainerPreviewDoesNotRelaxDefaultOrIdentityListeners|PrepareModel|RecoveryProcessHost)' -count=1
RUN go test -mod=readonly -race ./internal/recoveryprocess ./internal/recoverycontrol -count=1
RUN go test -mod=readonly ./internal/modelgateway ./internal/modelruntime -count=1
ARG RUNVERGE_VERSION=0.14.0-alpha.3
RUN mkdir -m 0755 /out && python3 scripts/build_native_bundle.py --output /out/bundle --version "$RUNVERGE_VERSION" > /out/build-report.json
RUN umask 022 && hash="$(sha256sum /out/bundle/bundle.json | cut -d ' ' -f 1)" && /out/bundle/bin/platform bundle install --source /out/bundle --destination /out/installed --manifest-sha256 "$hash"
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -buildvcs=false -o /out/healthcheck ./cmd/healthcheck && mkdir -m 0755 /out/runtime-root && mkdir -m 0700 /out/runtime-root/state /out/runtime-root/pilot-db /out/runtime-root/pilot-runtime

# Verify on the target Linux system, with a fresh owned PostgreSQL cluster.
# The final image depends on this stage; a cross-build alone is insufficient.
FROM postgres:18.6-bookworm@sha256:5c4783a8cc3f0074912164f94dfa1be4e043438f0f707cf968d7af9a0d31a2c8 AS native-check
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*
COPY scripts /src/runverge/scripts
COPY --from=build --chown=postgres:postgres /out/bundle /opt/bundle
COPY --from=build --chown=postgres:postgres /out/installed /opt/installed
USER postgres
RUN python3 /src/runverge/scripts/verify_native_bundle.py --bundle /opt/bundle --manifest-sha256 "$(sha256sum /opt/bundle/bundle.json | cut -d ' ' -f 1)" --evidence /tmp/linux-native-smoke.json --team-pilot

FROM scratch AS evidence
COPY --from=native-check /tmp/linux-native-smoke.json /linux-native-smoke.json
COPY --from=build /out/build-report.json /build-report.json

# Optional test-only target. The default runtime below contains neither model
# weights nor this peer, and does not download or start a model implicitly.
FROM build AS model-pilot-tools
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -buildvcs=false -o /out/mcp-read-server ./tests/fixtures/mcp-read-server
RUN CGO_ENABLED=0 go test -c -mod=readonly -o /out/storage-pilot.test ./internal/storage

FROM native-check AS model-pilot-runtime
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY --from=model-pilot-tools --chown=postgres:postgres /out/mcp-read-server /opt/test-tools/mcp-read-server
COPY --from=model-pilot-tools --chown=postgres:postgres /out/storage-pilot.test /opt/test-tools/storage-pilot.test

# Opt-in browser walkthrough against this same installed API and fresh database.
# Locked tooling and browser binaries are excluded from the default image.
FROM model-pilot-runtime AS browser-pilot-runtime
USER root
COPY --from=web-dependencies /usr/local/bin/node /usr/local/bin/node
COPY --from=web-dependencies /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
COPY tests/browser-tools/package.json tests/browser-tools/package-lock.json /opt/browser-tools/
RUN node /usr/local/lib/node_modules/npm/bin/npm-cli.js ci --prefix /opt/browser-tools --ignore-scripts --no-audit --no-fund && \
    PLAYWRIGHT_BROWSERS_PATH=/opt/browser-tools/browsers node /opt/browser-tools/node_modules/playwright/cli.js install --with-deps chromium && \
    chmod -R a+rX /opt/browser-tools
USER postgres

# Opt-in fixture tool; the runtime image has no seed or test executable.
FROM go-dependencies AS recovery-fixture-tools
COPY internal ./internal
COPY tests/fixtures/recovery-accounting-source ./tests/fixtures/recovery-accounting-source
COPY tests/fixtures/recovery-usage-peer ./tests/fixtures/recovery-usage-peer
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -buildvcs=false -o /out/recovery-accounting-source ./tests/fixtures/recovery-accounting-source
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -buildvcs=false -o /out/recovery-usage-peer ./tests/fixtures/recovery-usage-peer

FROM scratch AS recovery-usage-peer
COPY --from=recovery-fixture-tools /out/recovery-usage-peer /recovery-usage-peer
USER 10001:10001
ENTRYPOINT ["/recovery-usage-peer"]

FROM scratch AS recovery-fixture-runtime
COPY --from=recovery-fixture-tools /out/recovery-accounting-source /recovery-accounting-source
USER 10001:10001
ENTRYPOINT ["/recovery-accounting-source"]

FROM scratch AS runtime
COPY --from=native-check --chown=10001:10001 /opt/installed /app
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY --from=build /out/healthcheck /usr/local/bin/runverge-healthcheck
# Copy state as a child directory; COPY otherwise creates its destination as 0755.
COPY --from=build --chown=10001:10001 /out/runtime-root/ /
USER 10001:10001
WORKDIR /app
ENV HOME=/tmp TZ=UTC
EXPOSE 8080
ENTRYPOINT ["/app/bin/platform"]
CMD ["serve", "--container-preview", "--listen", "0.0.0.0:8080"]
