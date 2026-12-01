# RunVerge on Linux with organization sign-in

Run this profile on a Linux server with Docker Engine and Compose 2.24.4 or later.
It serves the Workspace over HTTPS and uses one configured OpenID Connect issuer.
The HTTPS port starts on host loopback. For team access, bind it to a private
interface reachable by the team and use a certificate the team's browsers trust.
This is the organization deployment preview for test data.
[Docker Compose version and port overrides](https://docs.docker.com/reference/compose-file/merge/#replace-value)

## Set up the provider and private files

For an unpacked package, use [the organization setup helper](ORGANIZATION-BUNDLE.md#prepare-organization-settings).
Use the commands below when preparing the same settings from source.

Register a web client with your identity provider. Use Authorization Code with
S256 PKCE, client authentication with `client_secret_basic`, and the exact
callback `https://workspace.example.test:8443/auth/oidc/callback`. Replace the
example origin with the actual HTTPS address employees will open. Obtain the
full TLS certificate chain with its leaf first and its private key.

For a Keycloak realm, use the [client template and enrollment guide](KEYCLOAK.md).

From the source checkout or unpacked bundle, create database settings for a
fresh installation.

```sh
python3 scripts/server_setup.py
sudo install -d -o 10001 -g 10001 -m 0700 deploy/private/identity
```

Use this example to prepare `oidc.json` in a private staging directory.

```json
{
  "issuer": "https://login.example.test",
  "client_id": "runverge-workspace",
  "public_origin": "https://workspace.example.test:8443",
  "redirect_uri": "https://workspace.example.test:8443/auth/oidc/callback",
  "token_auth_method": "client_secret_basic",
  "client_secret_ref": {"file": "client-secret"},
  "deployment_seed_ref": {"file": "deployment-seed.b64"}
}
```

Store the provider's client secret in `client-secret`. Use
`openssl rand -base64 32 > deployment-seed.b64` in the private staging directory
with `umask 077`. Keep this seed with the deployment's protected recovery
materials. Replacing it invalidates existing login transactions and CSRF tokens.
If the IdP uses a private CA, add its certificate as `idp-ca.pem` and set
`"root_ca_file": "idp-ca.pem"` in `oidc.json`.

Name the Workspace certificate chain `tls.crt` and its key `tls.key`. Install
each file into `deploy/private/identity` as the container user with mode 0600.

```sh
sudo install -o 10001 -g 10001 -m 0600 \
  oidc.json client-secret deployment-seed.b64 tls.crt tls.key \
  deploy/private/identity/
```

Install the optional CA file with the same ownership and mode. The API mounts
these files read-only. Store this directory outside Git and the build context.

## Start the deployment

For a prebuilt installation, follow the [bundle guide](ORGANIZATION-BUNDLE.md#load-the-image-and-start).
To build from source, use the commands below. Keep `COMPOSE_FILE` set for later
commands against this installation.

```sh
export COMPOSE_FILE=deploy/compose.yaml:deploy/organization.compose.yaml
export RUNVERGE_HTTPS_PORT=8443
docker compose up --build --wait
```

For team access, set `RUNVERGE_HTTPS_BIND` to the server's private address before
startup. Update the origin and callback when changing the browser-facing host or
port. Compose publishes only the HTTPS API and Workspace port. The readiness
check authenticates the configured certificate and checks the database.

## Enroll the first owner

For a bundle installation, use `docker compose --env-file "$SETTINGS/compose.env"`
for the commands below. [See the bundle's first-owner commands](ORGANIZATION-BUNDLE.md#sign-in-as-the-owner).

```sh
docker compose --profile admin run --rm admin bootstrap-dedicated \
  --state-dir /state --name "My organization"
```

The bootstrap prints the owner principal ID. Ask the identity administrator for
the owner's stable `sub` value for this exact issuer and client. Link it on the
trusted server.

```sh
docker compose --profile admin run --rm admin link-identity \
  --issuer https://login.example.test \
  --subject OWNER_SUBJECT --principal OWNER_PRINCIPAL_ID
```

Open the HTTPS Workspace and choose **Sign in through your organization**.
In **Members**, add the task author and reviewer as regular members. Choose
**Corporate account** and enter each person's stable subject for the displayed
provider. RunVerge checks that exact issuer and subject when the employee
signs in. See [where to find the subject in Keycloak](KEYCLOAK.md#enroll-the-owner-and-employees).

After confirming the owner's SSO sign-in, use **Security** to require this issuer
for human logins. The dedicated bootstrap keeps its recovery material in the
private admin volume. Employees use the corporate sign-in screen.

## Run a task and remove access

Configure one model and publish an agent using your organization's model settings.
The author starts a task using a short source passage. For a first trial, use
this prompt with the task's attempt limit set to one.

> Draft an announcement using only these facts. The demo takes place on
> November 12 in room 200. Nina takes registrations through November 8.
> There are 10 places.

The author opens the saved draft and chooses **Send to a colleague for review**.
The colleague opens **Assigned to me**, checks the date, room, name, registration
deadline and number of places, then records a decision. If the colleague selects
**Request changes**, the author can open **Edit manually**, save the correction,
and choose **Prepare for review** followed by **Send back for review**. The same
colleague receives the corrected draft. Both decisions stay in the task history.

In **Members**, edit a participant and turn off **Allow access to this
organization** to remove their organization access. Revoking old credentials
ends existing sessions and still lets an active member sign in again. Disabling
the membership also keeps the organization unavailable on a new sign-in.

Keep the original database volume, private files and project settings together
across restarts. Choose the [local CPU model profile](ORGANIZATION-BUNDLE.md#run-the-bundled-cpu-model)
for this deployment or configure an [OpenRouter model](OPENROUTER.md#installed-organization-on-linux).
This profile covers a single deployment and an explicit OIDC mapping per
person. Provider-specific compatibility and production recovery have separate
acceptance requirements.

## Run more tasks in parallel

Set `RUNVERGE_WORKER_REPLICAS` in the environment used for this project.
The default is one. Each replica adds one execution slot. The bundled local
CPU model still serves one inference at a time. Organization admission and
spending limits apply across all replicas.

For a running installation, set `PROJECT` to its name from
`docker compose ls` and use the same files and settings as at startup.

```sh
export RUNVERGE_WORKER_REPLICAS=2
docker compose -p "$PROJECT" up --no-deps --no-build --pull never --wait worker
docker compose -p "$PROJECT" ps worker
```

Save the setting alongside the project's Compose environment so it is
available for subsequent starts and upgrades. Before reducing the count,
let active tasks finish. The [bound source shutdown profile](RECOVERY-CONTAINER-STOP.md)
accepts one API and one to seven worker replicas. The Linux ARM64 rehearsal
ran two workers, retained both results after upgrade and restart, and
included both worker processes in the source shutdown plan.

## Update an alpha.8 organization in place

Plan downtime for the API and workers. Ask the team to pause submissions
and wait for active work to finish. Keep the original Compose files,
project name, private directory and HTTPS address.

Use the private archive key already saved for this installation. If the
installation has no key, generate one with the installed API image from the
original project directory. Set `PROJECT` to the installed project name from
`docker compose ls` and `SETTINGS` to its existing private settings directory.

```sh
ARCHIVE_HOME="$HOME/runverge-backups/$PROJECT"
install -d -m 0700 "$HOME/runverge-backups" "$ARCHIVE_HOME" "$ARCHIVE_HOME/keys" \
  "$ARCHIVE_HOME/updates"
OLD_IMAGE="$(docker inspect --format '{{.Image}}' "$(docker compose -p "$PROJECT" ps -a -q api)")"
docker run --rm --pull never --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$ARCHIVE_HOME/keys,target=/keys" \
  "$OLD_IMAGE" recovery backup-keygen --out /keys/archive-keys.json
```

Check the new organization archive's checksum and unpack it. From that
bundle, run the update helper with a new operation directory:

```sh
python3 scripts/compose_upgrade.py --project "$PROJECT" --directory "$SETTINGS" \
  --keys-file "$ARCHIVE_HOME/keys/archive-keys.json" \
  --out-dir "$ARCHIVE_HOME/updates/team-beta"
```

The helper locates the installed Compose files and database. It stops the
API and workers, creates and verifies an encrypted archive with the original
image, and saves the receipt. It pins the new image in
`$SETTINGS/compose.env`, then runs the migrations. Once migration succeeds,
it starts the API and waits for readiness before starting the workers.
PostgreSQL stays in its existing container and volume.

For an alpha.8 installation that used shell settings, the helper saves the
installed project, files, private directory and HTTPS binding. Supply the
original `RUNVERGE_MODEL_ENV_FILE` if you set one. For subsequent Compose
commands use `--env-file "$SETTINGS/compose.env"` from the original project
directory. Keep using the original `--scale worker=COUNT` option on later
starts if your original profile set the count through that option.
If migration fails, inspect the migrate service and repeat the
same command with the same update directory. Keep the archive key and
receipt digest available for [recovery](RECOVERY-ARCHIVES.md#create-and-select-a-backup).
To inspect the data from before a committed schema change,
[restore the backup in a separate project](#restore-a-pre-upgrade-backup-for-inspection).

Verify that a regular member can sign in and start a task, the original
review is visible and a disabled member is still denied organization access.

### Check a model request interrupted before its response

If a worker stopped after sending a model request, check the task after the
old worker's lease expires. In the tested alpha.8 upgrade, the new worker
marked the task as blocked with an unknown model outcome. The previous
draft, review, dispatch record and reserved amount remained available.

Use the task's events and budget to identify the open reservation. Use
evidence from the model provider to reconcile the charge. A separate
attempt requires approval of its potential cost and uses the available
budget. The Linux ARM64 rehearsal used one interrupted revision and a
local test model service.

## Restore a pre-upgrade backup for inspection

Use the archive created by `scripts/compose_backup.py` and the receipt digest
saved separately at creation. Choose a new `TARGET_PROJECT` and a compatible
loaded runtime image in `NEXT_IMAGE`. Give the new project its own private
settings, database volume and HTTPS port. Keep source processes and
credentials away from the new database. Create the API container without
starting it. PostgreSQL is the only running service after setup. The Linux
ARM64 rehearsal imported an alpha.8 backup into the SQL032 development image.

```sh
export COMPOSE_FILE="${COMPOSE_FILE:-deploy/compose.yaml:deploy/organization.compose.yaml}"
export RUNVERGE_IMAGE="$NEXT_IMAGE"
export RUNVERGE_PRIVATE_DIR="$HOME/runverge-recovery-$TARGET_PROJECT"
export RUNVERGE_HTTPS_PORT=8444
python3 scripts/server_setup.py --directory "$RUNVERGE_PRIVATE_DIR"
sudo install -d -o 10001 -g 10001 -m 0700 "$RUNVERGE_PRIVATE_DIR/identity"
docker compose -p "$TARGET_PROJECT" up --no-build --pull never --wait db
docker compose -p "$TARGET_PROJECT" run --rm --no-deps --pull never -T migrate
docker compose -p "$TARGET_PROJECT" up --no-start --no-deps --no-build --pull never api
python3 scripts/compose_restore.py inspect --project "$TARGET_PROJECT"
```

Use the inspected `installation_id` as `TARGET_INSTALLATION_ID` and the
separately recorded `receipt_sha256` as `RECEIPT_SHA256`. The intent
directory holds the target's database connection and import identity.
Keep it separate from the backup and keys.

```sh
INTENT_DIR="$HOME/runverge-recovery-$TARGET_PROJECT-intents"
install -d -m 0700 "$INTENT_DIR"
python3 scripts/compose_restore.py import --project "$TARGET_PROJECT" \
  --backup-dir "$ARCHIVE_HOME/archives/pre-upgrade-001" \
  --keys-file "$ARCHIVE_HOME/keys/archive-keys.json" \
  --expected-receipt-sha256 "$RECEIPT_SHA256" \
  --expected-installation-id "$TARGET_INSTALLATION_ID" \
  --intent-out "$INTENT_DIR/target.json" --confirm-new-target
```

`committed_held` confirms the import. Ordinary sign-in and execution stay
disabled. If the command stops before reporting success, inspect the
same target with the saved intent before attempting another import.

```sh
python3 scripts/compose_restore.py inspect --project "$TARGET_PROJECT" \
  --intent-file "$INTENT_DIR/target.json"
```

If the archive was made from an already held installation, add the exact
`--backup-dir` and `--keys-file` used during import to check its retained
recovery history.

Use [current recovery access](RECOVERY-READING.md) to read a restored draft.
For this Compose target, run the recovery reader inside the selected database
container's network namespace. Put the independently reviewed `scopes.json`
in `READ_HOME` with mode 0600.

```sh
READ_HOME="$HOME/runverge-recovery-$TARGET_PROJECT-reader"
install -d -m 0700 "$READ_HOME"
TARGET_DB="$(docker compose -p "$TARGET_PROJECT" ps -q db)"
TARGET_IMAGE="$(docker inspect --format '{{.Image}}' "$(docker compose -p "$TARGET_PROJECT" ps -a -q api)")"
held_recovery() {
  docker run --rm --pull never --network "container:$TARGET_DB" \
    --read-only --cap-drop ALL --security-opt no-new-privileges:true \
    --log-driver none --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$INTENT_DIR,target=/intent,readonly" \
    --mount "type=bind,source=$READ_HOME,target=/read" \
    "$TARGET_IMAGE" recovery "$@"
}
```

In the reader guide, use `held_recovery` in place of `platform recovery`,
`/read` for `PRIVATE`, and `/intent/target.json` for the target config.
For a planned move that will take new work, follow the separate
[source retirement and handoff procedure](RECOVERY-CONTAINER-STOP.md#retire-the-source-for-one-recovery-destination).
