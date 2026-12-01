# Install the RunVerge organization bundle

The bundle supplies a prebuilt RunVerge image, the organization Compose profile
and the backup and recovery commands. Use a 64-bit Linux server with Docker
Engine, Compose 2.24.4 or later, Python 3 and access to the local Docker socket.
Choose the amd64 archive for x86-64 or the arm64 archive for AArch64. This is a
development bundle for test data.

For a first team task, [compare two supplier offers](../examples/supplier-offers/README.md). One employee sends a comparison to a colleague, who can check the original terms, return a correction or accept the result. The sample is available in the Workspace task form after the agent is published.

## Unpack and prepare a fresh project

Compare the archive's SHA-256 with the matching entry in the separately supplied
checksum file. Set `ARCHIVE` to the filename and unpack it with the supplied
file permissions.

```sh
sha256sum "$ARCHIVE"
tar -xzpf "$ARCHIVE"
cd "${ARCHIVE%.tar.gz}"
sha256sum -c SHA256SUMS
```

## Install and sign in

You need a Linux Docker Engine with access to its local socket, the Compose plugin, and Python 3. Use a private server address reachable from the employees' browsers. Prepare these inputs before starting:

| What to get | Where it goes |
| --- | --- |
| The HTTPS address employees will open | `public_origin`, including a nondefault port. Register this exact address followed by `/auth/oidc/callback` as the OIDC redirect URI. |
| The issuer, client ID and first owner's stable subject (`sub`) | Set `issuer`, `client_id` and `owner_subject` in the setup JSON. Ask your identity administrator for the subject issued to this client. [Keycloak instructions](KEYCLOAK.md#register-the-workspace-client) |
| The OIDC client secret, Workspace TLS certificate chain and its unencrypted key | Place them in a directory you own as `client-secret`, `tls.crt` and `tls.key`. Set the secret and key to mode 0600. Include `idp-ca.pem` if the issuer uses a private CA. Point `identity_files` at that directory. |
| The server's private interface address | Set `bind` to that IP. Use `127.0.0.1` for access through a local reverse proxy. Set optional `https_port` if the listening port differs from the public origin. |

From the unpacked bundle, copy `deploy/organization-install.example.json` to `$HOME/runverge-setup.json` and edit the copy. Relative paths resolve beside the setup file. The template sets an initial organization spending budget of USD 100 (`budget_microusd` is measured in millionths of a US dollar). Edit it before the first install. The template creates `$HOME/runverge-settings` and looks for identity files in `$HOME/runverge-identity`. Choose a fresh settings directory for a new organization. Keep secrets in the identity files. To use a cached GGUF, set `local_model_file` to its path. To install with a hosted model, set `local_model` to false and register the model after startup.

```sh
python3 scripts/organization_install.py --config "$HOME/runverge-setup.json" --check &&
python3 scripts/organization_install.py --config "$HOME/runverge-setup.json"
```

The check reports the archive architecture, Docker Compose version, listener, OIDC callback and whether the settings directory belongs to a new or existing installation. For a new installation it checks that the identity files can be read and the Workspace certificate and key form a pair. For an existing installation, `previously_installed` means the saved setup and project volumes were found. Use Workspace sign-in to check service availability and the identity provider. The input check does not start containers. The installation command prints a JSON object; open the URL in `workspace`.

For deployment automation you can also supply the same values directly:

```sh
SETTINGS="$HOME/runverge-settings"
python3 scripts/organization_install.py --directory "$SETTINGS" \
  --identity-files "$HOME/runverge-identity" \
  --public-origin https://workspace.example.test:8443 \
  --issuer https://login.example.test/realms/engineering \
  --client-id runverge-workspace --owner-subject "$OWNER_SUBJECT" \
  --name "Pilot team" --bind 192.168.1.10 --local-model
```

The installer loads the checked image, creates a new Compose project and
enrolls that exact OIDC identity as the owner. It prints the Workspace address
and project name. Open Workspace and choose **Sign in through your
organization**. With `--local-model` the installer also registers the bundled
CPU model. To add a hosted model to this same organization, follow the
[OpenRouter setup](OPENROUTER.md#installed-organization-on-linux).

If you already have the bundled Qwen2.5 1.5B GGUF, add `--local-model-file /path/to/weights.gguf` alongside `--local-model`. The installer verifies the pinned SHA-256 in the project’s model volume before starting inference. The required container images must also be on the server or reachable in their registries.

The first startup can download the pinned dependency images and model
weights. If interrupted, repeat the same command with the same inputs.
Use the saved `compose.env` for subsequent restarts and the
[upgrade procedure](ORGANIZATION-COMPOSE.md#update-an-alpha8-organization-in-place)
to change versions. The following sections describe the individual setup
steps for operators who prefer to run them separately.

## Try a task with a colleague

1. As the owner, open **Tasks → Set up your first agent**. Review the suggested
   instructions, model and spending limit, then choose **Create and publish**.
   Publishing makes the agent available to the organization.
2. Enroll two colleagues under **Members**. One can open **Start your first
   task**, choose **Summarize text** and submit the editable sample. Model
   execution starts when the colleague submits the task.
3. When the draft appears, assign it to the other colleague. They open
   **Assigned to me**, check the draft against the input and accept it or
   request changes. The author can see the decision in the task history.

For work that needs an agent to check a first draft, [create a team of two published agents](TEAM-REVIEW.md#create-the-team). The task author and the colleague making the final decision each use their own Workspace account.

The [review walkthrough](ORGANIZATION-COMPOSE.md#run-a-task-and-remove-access)
includes member enrollment and removal.

## Prepare organization settings

Register an OIDC web client for the Workspace address with Authorization Code,
S256 PKCE and `client_secret_basic`. Its redirect URI is the exact HTTPS
Workspace origin followed by `/auth/oidc/callback`. For Keycloak, follow the
[client registration guide](KEYCLOAK.md#register-the-workspace-client).

Keep the client secret, Workspace certificate chain and matching unencrypted key
in a private directory that you own. Use the filenames `client-secret`, `tls.crt`
and `tls.key`. Set the secret and private key to mode 0600. Include `idp-ca.pem`
if the identity provider uses a private CA. Install the Workspace certificate
chain that your employees' browsers trust.

Run the setup helper as the Linux account that runs Compose. Choose a new
settings directory. The helper generates the database credentials and the OIDC
deployment seed and installs the identity files for the API's container user.
It uses `sudo install` for ownership on a rootful Docker host.

```sh
SETTINGS="$HOME/runverge-organization-private"
WORKSPACE_ORIGIN=https://workspace.example.test:8443
OIDC_ISSUER=https://login.example.test/realms/engineering
python3 scripts/organization_setup.py --directory "$SETTINGS" \
  --identity-files "$HOME/runverge-identity" --project-name runverge-organization \
  --public-origin "$WORKSPACE_ORIGIN" --issuer "$OIDC_ISSUER" \
  --client-id runverge-workspace --bind 192.168.1.10 --local-model
```

Set `--bind` to the server's actual private IP for team access. With the default
`127.0.0.1`, Workspace is available on the server. Use `--https-port` when a
reverse proxy listens on a different port from the one on the Docker host.
Omit `--local-model` when using an existing model provider. The helper puts the
selected profiles and addresses in `$SETTINGS/compose.env` so later commands
use the same project. Keep that file and the private directory with the
installation's recovery materials.

## Load the image and start

Run these commands from the unpacked directory in a shell dedicated to this
installation. Compose gives existing shell variables precedence over the
settings file.

```sh
docker load --input image.tar.gz
docker compose --env-file "$SETTINGS/compose.env" up --no-build --wait --wait-timeout 3900
```

The prebuilt profile selects the loaded RunVerge image. Docker can download
the pinned PostgreSQL image if it is absent. Keep using
`docker compose --env-file "$SETTINGS/compose.env"` from the unpacked directory
for logs, restarts and administrator commands.

## Sign in as the owner

```sh
docker compose --env-file "$SETTINGS/compose.env" --profile admin run --rm admin \
  bootstrap-dedicated --state-dir /state --name "Pilot team"
```

Set `OWNER_PRINCIPAL_ID` to the ID printed by the bootstrap and `OWNER_SUBJECT`
to the owner's stable subject from the identity provider for this client.
[Find the subject in Keycloak](KEYCLOAK.md#enroll-the-owner-and-employees).

```sh
docker compose --env-file "$SETTINGS/compose.env" --profile admin run --rm admin \
  link-identity --issuer "$OIDC_ISSUER" --subject "$OWNER_SUBJECT" --principal "$OWNER_PRINCIPAL_ID"
```

Open the Workspace address and choose **Sign in through your organization**.
Add two regular members under **Members** and try
[a task and a colleague's review](ORGANIZATION-COMPOSE.md#run-a-task-and-remove-access).
To increase capacity, set the [worker count](ORGANIZATION-COMPOSE.md#run-more-tasks-in-parallel).

To turn failed GitHub Actions runs into reviewable drafts, follow the
[GitHub Actions setup for Compose](GITHUB-CI.md#enable-the-receiver-in-the-organization-bundle).

For an existing installation, use the
[upgrade procedure](ORGANIZATION-COMPOSE.md#update-an-alpha8-organization-in-place).
It creates and checks an encrypted archive before updating. To inspect an
archive in a separate installation, use the
[held restore procedure](ORGANIZATION-COMPOSE.md#restore-a-pre-upgrade-backup-for-inspection).
For a reviewed handoff that can take new work, follow the
[recovered application setup](RECOVERY-PROVISIONING.md#start-the-recovered-compose-application).

## Run the bundled CPU model

Use `--local-model` during setup to try the first team task with the bundled CPU
model. The startup command above includes the model download and readiness
check when you select this option.

Allow at least 4 GB of available RAM for the RunVerge stack and room on disk
for the images, database and 986 MB of model weights. First startup needs
internet access for the dependency images and
[the pinned Qwen model file in Ollama's registry](https://ollama.com/library/qwen2.5:1.5b/blobs/183715c43589).
The loader verifies the weights and stores them in the project's model volume.
If the download is interrupted, run the same command again to resume it.
The CPU server runs Qwen2.5 1.5B with one inference slot. Its HTTP endpoint
listens inside the worker's network namespace.

After enrolling the owner, use the organization ID printed by the bootstrap:

```sh
docker compose --env-file "$SETTINGS/compose.env" run --rm worker \
  install-model --compose-local-organization ORGANIZATION_ID
```

In **Agents**, choose `qwen2.5-1.5b-instruct` and publish the agent. Start with a
short task based on supplied facts and ask a colleague to check the draft.
The model profile has a zero API tariff. Server costs are separate.

Keep the full Compose file list for restarts and backup operations. The
encrypted organization backup retains the installed model profile and task
history. For a deployment restored with this option, Compose can download and
verify the model weights again.

## Connect a read-only MCP document source

For example, give a purchasing agent access to the approved spending policy. Use an HTTPS MCP tool that returns text and is reachable from the worker. Choose a service that grants the worker network access to only the documents this organization may read. This command supports a service that needs no bearer token. Every employee allowed to run the agent may be able to read those documents.

From the unpacked bundle, copy `deploy/mcp-document.example.json` into your private settings directory. Set `endpoint`, the server's exact `remote_tool`, its JSON argument schema, the destination employees will see and the price ceiling per call in USD. Use `"0"` only when your service has no API charge. For an internal address, explicitly enable `allow_private_network`. For an internal certificate authority, supply its PEM certificate in `trusted_ca_pem`. The worker verifies the server's certificate. Set `require_distinct_approver` if a separate person must authorize a read.

```sh
env -i HOME="$HOME" PATH="$PATH" docker --host unix:///var/run/docker.sock compose --env-file "$SETTINGS/compose.env" --profile admin run --rm -T --no-deps --pull never admin organization-mcp-read < "$SETTINGS/document-source.json"
```

The command registers the tool for the organization in the admin volume. It prints the organization, tool ID and version. Repeat the same profile to confirm its registration. To change it, increment the version and publish a new agent version with the updated tool. Registration makes no request to the document service.

In Workspace, create an agent, select a tool-capable model and choose **Purchasing policy** under **Tools**. Publish the agent and open its task link. Ask it to read the policy and quote the section that answers a specific question. Open **Actions** to inspect and prepare the proposed read. If the model returned an ordinary draft, choose **Prepare action**, select the document tool and enter the arguments its schema requires. An owner or administrator opens the exact action and approves it. The task author then opens the approved action and confirms dispatch. Approval alone sends no request. After continuing the model with the read result, open **Result**. Under **Documents sent to the model**, select the tool name to see the saved source text beside the answer. Check the quotation before accepting the document. The same source stays available when reviewing a manual correction based on that answer. Separate tool reads remain available under task artifacts. The model and its provider may receive the document text when the task continues, so choose a model authorized for this source.

### Read a document behind a bearer token

Use a service token that grants read access to the intended document server. The server sees this service identity. RunVerge records which member requested the read and who approved it.

In the private document-source JSON set `"authentication": "bearer"`. Check the HTTPS endpoint, remote tool name and trusted CA before enrolling. Put the token alone in a separate file owned by the operator with mode 0600. From the unpacked organization bundle run:

```sh
python3 scripts/organization_document_source.py --directory "$SETTINGS" \
  --profile "$SETTINGS/document-source.json" --token-file "$SETTINGS/document.token"
```

To rotate, supply the replacement token with the same profile and run the same command. Workers read the replacement on their next dispatch. A request already in flight can finish with the earlier token. A new endpoint, trust root or profile version requires explicit enrollment. The worker-only Docker volume holds the installed token. Database backups contain only its binding. This helper supports a running dedicated installation. A recovered deployment fences historical tool profiles and uses separate administration. Re-enrollment on such a target is not supported by this helper.

If enrollment stops after the profile is registered, repeat the command. A new source without its token pauses before any network call. Resume the paused task explicitly after setup.
