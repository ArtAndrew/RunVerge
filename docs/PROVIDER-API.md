# Local provider control API

Run the controller on the trusted Linux operator host. It serves HTTP over a
private Unix socket. A client runs under the same OS account and supplies its
own provider credential. Tenant Workspaces and the execution engine keep their
existing listeners and authentication. This profile is for local test data.

## Start the controller

Unpack the Linux bundle for the host, verify its checksums and change into its directory as described in the [installation guide](ORGANIZATION-BUNDLE.md#unpack-and-prepare-a-fresh-project). Both tenants share the packaged application image. Each gets its own database volume, network, Workspace address and bootstrap credential. The default trial uses a loopback address and local credentials. For employee access, [prepare corporate sign-in](#corporate-sign-in-for-a-customer) before creating the tenant.

Run these commands once in an operator shell. Loading the application image requires no build. The PostgreSQL pull needs a registry connection unless the pinned image is already present.

~~~sh
provider_state="$HOME/runverge-provider-state"
policy_dir="$HOME/runverge-provider-access"
socket_dir=$(mktemp -d /tmp/runverge-provider.XXXXXXXX)
mkdir -m 700 "$provider_state" "$policy_dir"
image_id=$(python3 scripts/provider_api.py bundle-image) || exit 1
postgres=$(awk '/^    image: postgres:/{print $2}' deploy/compose.yaml)
docker --host unix:///var/run/docker.sock image inspect "$postgres" >/dev/null 2>&1 ||
  docker --host unix:///var/run/docker.sock pull "$postgres"

python3 scripts/provider_api.py keygen \
  --principal panel-operator --tenant '*' \
  --allow read --allow review --allow provision --allow suspend \
  --allow resume --allow export --allow delete \
  --allow usage_read --allow usage_sample \
  --out "$policy_dir/operator.header" --policy-out "$policy_dir/policy.json"

python3 scripts/provider_api.py serve --state-dir "$provider_state" \
  --socket-dir "$socket_dir" --policy "$policy_dir/policy.json" --image-id "$image_id"
~~~

The header file contains the secret. Supply it directly to curl so it stays out
of the command arguments. The policy stores only a key fingerprint and its
scopes. Issue separate credentials for different operators or integrations.
Use `--tenant trial-a --allow read` for a reader limited to one customer.
Additional `keygen` calls return a policy entry to place in the private
policy's `credentials` array. Replace the policy atomically. Removing an entry
revokes that credential at the next request and before queued work is dispatched.

## Corporate sign-in for a customer

Before creating the tenant, assign a dedicated DNS hostname. Configure the OIDC client with the exact callback `https://WORKSPACE_HOST/auth/oidc/callback`. Route that hostname to the chosen host loopback HTTPS port through your HTTPS ingress. Supply the certificate and matching key for the Workspace, the client secret, and optionally the issuer CA as described in the [identity file guide](ORGANIZATION-BUNDLE.md#install-and-sign-in). Use the stable subject of the employee who should become the owner.

The trusted host operator prepares the profile once. Keep the identity files and registry private. The command needs permission to install runtime files for UID 10001.

~~~sh
python3 scripts/provider_identity.py --state-dir "$provider_state" --tenant trial-a prepare \
  --identity-files "$HOME/trial-a-identity" --issuer "$issuer" --client-id "$client_id" \
  --public-origin "$workspace_origin" --https-port 18081 --owner-subject "$owner_subject"
~~~

The response contains the profile ID. Retrieve it later with `show` in place of `prepare`. In the provisioning request below, add `"sso_profile":"sso_…"` with that exact ID and the enrolled port. Each profile is bound to one tenant. The controller returns the Workspace HTTPS URL. The owner signs in through the identity provider and enrolls colleagues under **Members**. SSO installs use the corporate sign-in URL for the owner handoff. New installations start with the mixed login policy. An authenticated owner can then require the configured OIDC issuer for human access under the organization login policy.

After deleting the tenant, or to cancel an unused enrollment, run `python3 scripts/provider_identity.py --state-dir "$provider_state" --tenant trial-a retire` on the operator host. This erases the staged identity directory. The registry retains the profile reference and reserves the browser hostname. Revoke the client at the IdP and manage the original input files separately.

### Give employees a local model

On a new tenant, pass `--local-model-file /path/to/qwen.gguf` to the host operator's `prepare` command above. The supported file is Qwen2.5-1.5B-Instruct GGUF, 986048512 bytes, SHA-256 `183715c435899236895da3869489cc30ac241476b4971a20285b1a462818a5b4`. Load the runtime image on the provider host once:

~~~sh
docker --host unix:///var/run/docker.sock pull ghcr.io/ggml-org/llama.cpp:server@sha256:4d2de15a0ffbce704777c64026b40512a71e0bbc0b303a5fe5ea9bf71760dff9
~~~

The registry stores one verified copy of the weights. For subsequent tenants on this registry, use `prepare --local-model` with the usual sign-in options. Provisioning registers the model in that tenant. In Workspace choose **Agents**, create an agent, select `qwen2.5-1.5b-instruct` and publish it. An organization owner can [change the output limit in Workspace](LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team) after installation. Each installation runs its own inference process with a single request slot. The worker reaches it on loopback. Suspending the installation also stops inference. The shared weights remain available after deleting a tenant.

Allow memory for one model process per active model-enabled tenant. Installation and budget quotas do not reserve host RAM. Provider resource measurements include model process CPU; the task ledger records actual external model charges only when financial evidence exists. Use this profile on a fresh tenant. In-place model enrollment on an existing provider tenant and full recovery of this topology have not been verified.

## Update a dedicated tenant on the operator host

Use an operator checkout or bundle containing the upgrade command and verified export support. The original .14 and .15 bundles predate these host tools. Keep their contents intact. Set `candidate` to the absolute path of the unpacked target bundle. Check its published archive checksum and its internal SHA256SUMS. Run the lifecycle and upgrade commands from the newer operator directory. The controller and privileged host commands must use the same provider registry. Set `tenant` to the customer reference. Have the tenant's archive key available in a private directory separate from the backup destination. [Archive key setup](LINUX-SERVER.md#dedicated-installations-for-a-provider-trial)

1. Load the candidate image with `(cd "$candidate" && python3 scripts/provider_api.py bundle-image)`. Read the current generation and organization ID with the status command below. Preview the update while employees can still sign in. The preview checks the installed database's migration history and both image identities.
2. Schedule a maintenance window. Suspend the selected generation and read the new generation from the suspension receipt. Export the suspended installation into a fresh private directory. The helper opens the encrypted archive with its key and verifies its receipt before recording it in the tenant registry.
3. Apply the update using the suspended generation, the exact organization ID and the same archive key. The command checks the backup again, runs forward migrations, starts the new API and worker, and enrolls the packaged local response settings for model-enabled tenants. It returns the new active generation. A fresh corporate sign-in lets employees check their original tasks and review decisions.

~~~sh
python3 scripts/provider_provision.py --state-dir "$provider_state" --tenant "$tenant" --operation status
python3 scripts/provider_upgrade.py --bundle "$candidate" --state-dir "$provider_state" --tenant "$tenant" --expected-generation "$active_generation"

python3 scripts/provider_provision.py --state-dir "$provider_state" --tenant "$tenant" --operation suspend --expected-generation "$active_generation"
python3 scripts/provider_provision.py --state-dir "$provider_state" --tenant "$tenant" --operation export --expected-generation "$suspended_generation" --keys-file "$archive_key" --out-dir "$new_backup"
python3 scripts/provider_upgrade.py --bundle "$candidate" --state-dir "$provider_state" --tenant "$tenant" --apply --expected-generation "$suspended_generation" --confirm-organization-id "$organization_id" --keys-file "$archive_key"
~~~

If interrupted, retry the same apply command from the same candidate directory. It resumes the recorded upgrade. If the registry reports a change of identity, volume, network or image, inspect the host before taking further action. If Docker stopped midway through replacing a container and reports two containers for the same service, keep both stopped and have the host operator reconcile the old and replacement container identities before retrying. Retain the original bundle, the encrypted backup and the separate key. Rehearse disaster recovery separately. The dedicated provider CLI currently supports forward updates within one numbered organization preview series.

## Recover an exported customer's work on a clean host

At export time, save the successful JSON receipt somewhere independent of the backup and the provider registry. Record its `organization_id` and `receipt_sha256`. Keep the archive key in a separate private directory. For recovery, copy the encrypted archive, that key and the receipt to the replacement host. Install Docker Engine, Compose and Python 3, unpack the compatible organization bundle, verify its published checksum and make the pinned PostgreSQL image available locally.

From the unpacked bundle, run the following command. Set `receipt_sha256` from the saved export receipt. Use absolute paths and directories owned by the operator with mode 0700. Keep the new settings directory separate from the key and archive.

~~~sh
install -d -m 0700 "$HOME/runverge-recovery"
python3 scripts/provider_restore.py \
  --directory "$HOME/runverge-recovery/trial-a" \
  --backup-dir "$archive_dir" --keys-file "$archive_key" \
  --expected-receipt-sha256 "$receipt_sha256"
~~~

The command verifies the archive, creates a separate PostgreSQL volume on a private Docker network, imports the history and prints the target project and intent file. **`committed_held`** means the history is available for authorized recovery reads. Employees' previous sessions do not grant access. The ordinary API and workers stay stopped. Repeating the command with the same paths and receipt inspects the recorded target. If a failure leaves an unrecorded container or a partial import, keep it in place and use the [target inspection instructions](ORGANIZATION-COMPOSE.md#restore-a-pre-upgrade-backup-for-inspection).

To read a document, authorize a reader using the current access policy and select its candidate ID from `list-tasks`. The `read-result` output includes the document, its SHA-256, the recorded review decision when present and task costs at the backup cutoff. Those costs include work delegated to child agents. An unknown reservation can have a zero amount and still require reconciliation. [Recovery read commands](RECOVERY-READING.md#initialize-and-read)

## Submit and inspect an operation

Choose an unused port and an idempotency key specific to the operation.
Run these commands from another terminal with the same socket and policy paths. For a second Workspace, repeat both requests with `trial-b`, `Trial B`, port `18082` and key `create-trial-b-001`. Poll each operation until its state is `succeeded`. Each receipt identifies the organization and its Workspace address.

For owner handoff, the trusted host operator can get the Compose project name with `python3 scripts/provider_provision.py --state-dir "$provider_state" --tenant trial-a --operation status`. Use that project name, the tenant's port and its own settings directory when following the [private owner handoff](LINUX-SERVER.md#dedicated-installations-for-a-provider-trial).

~~~sh
curl --silent --show-error --unix-socket "$socket_dir/control.sock" \
  --header "@$policy_dir/operator.header" --header 'Content-Type: application/json' \
  --header 'Idempotency-Key: create-trial-a-001' \
  --data '{"operation":"provision","name":"Trial A","port":18081}' \
  http://localhost/v1/tenants/trial-a/operations

curl --silent --show-error --unix-socket "$socket_dir/control.sock" \
  --header "@$policy_dir/operator.header" \
  http://localhost/v1/tenants/trial-a/operations/create-trial-a-001
~~~

Use `/v1/tenants/{tenant}` as the prefix for the following endpoints.
Successful responses contain a `data` object. Error responses contain an
`error.code`.

| Method and suffix | Behavior |
| --- | --- |
| `GET` with no suffix | Saved tenant lifecycle and generation. The response identifies the registry as its source. |
| `GET /usage` and `POST /usage` | Read saved resource measurements or record one against the selected lifecycle generation. |
| `POST /operations` | Submit an operation with `Idempotency-Key`. Queued and running operations return `202`. Repeating the exact request returns its current state. A changed request with that key returns `409`. |
| `GET /operations/{key}` | Read the state, requester, available result and recent audit transitions. |
| `GET /operations` | List up to 50 operations. Continue with `?before=` and the returned `next_before`. |
| `POST /operations/{key}/retry` | Explicitly retry a safely repeatable operation in `needs_review` after inspecting the installation. |
| `POST /operations/{key}/acknowledge` | Record that the operator reviewed the uncertain outcome. The operation becomes `reviewed` and carries no success receipt. |

Provisioning takes `name`, `port` and optional `budget_microusd`. The server
supplies the pinned image ID. Suspend, resume, export and delete take
`expected_generation` from status. Delete also requires
`confirm_organization_id`. Retry and acknowledgment are available to the
requester and to operators with the `review` permission for that tenant.
Either route still requires permission for the original operation.

To enable export, start the server with `--keys-dir` and `--archives-dir`.
Use two separate private directories outside the checkout and registry.
Name each key file `{tenant}.json`. The server writes the archive under
`{tenant}/{idempotency-key}` in the archive directory and returns the receipt
digest. The archive and its keys stay in the host's private directories.

The controller records operations in the registry before running them.
An interrupted running operation enters `needs_review` on restart. An
interrupted export must be inspected outside the API. Review it before
acknowledging it or submitting a new export. Tenant services can keep running
during a controller outage. Remote access and the cloud provider's identity
integration are separate deployment work.

## Limit new installations

The registry admits at most 16 installations and a total initial organization
budget of 1,600,000,000 micro-USD by default. These are configurable admission
limits. Pending, active, suspended and deleting installations all occupy their
allocation. Only completed deletion releases it. A controller restart, failed
creation or repeated request does not release or duplicate an allocation.

Inspect the allocation before changing the limits. Use the returned revision
when configuring them, and a new idempotency key for each intentional change.

~~~sh
python3 scripts/provider_capacity.py --state-dir "$provider_state" show
python3 scripts/provider_capacity.py --state-dir "$provider_state" configure \
  --expected-revision 0 --idempotency-key capacity-first-001 \
  --max-installations 8 --max-initial-budget-microusd 800000000
~~~

The same operations are available as `GET /v1/capacity` and `POST /v1/capacity`.
They require separate `capacity_read` and `capacity_write` permissions with
`--tenant '*'`. Tenant-scoped readers cannot inspect provider-wide totals.
POST takes `Idempotency-Key` and this JSON body:

~~~json
{"expected_revision":0,"max_installations":8,"max_initial_budget_microusd":"800000000"}
~~~

The response to a change is the saved limits revision, author and timestamp.
An exact replay returns that revision even after subsequent changes. A changed
request with the same key or an outdated revision returns `409`. The controller
keeps an append-only history of revisions in its private journal. GET returns
current limits, allocated amounts, remaining capacity and lifecycle counts.
If another lifecycle operation holds the registry lock, these endpoints return
`503`; retry this read or the exact configuration request later.

Lowering a limit preserves existing installations and previously reserved
creations. `over_limit` reports an allocation above the new limit; new creation
is refused until capacity is available. Set both limits to zero to stop new
admissions. A quota refusal becomes a terminal `rejected` provisioning operation
with `installation_quota_exceeded` or `initial_budget_quota_exceeded`. After
capacity changes, submit a new intentional creation request with a new key.
The operator CLI and the API check the same registry under the same lock.

The budget total sums immutable **initial** organization budget allocations.
Task spending continues to use the execution engine's existing budget reservations.

## Measure an organization's resource use

Give the collection credential `usage_sample` for the relevant tenants. Give
the reporting credential `usage_read` for the tenants it may inspect. The
collector runs against the same local Docker socket and pinned placement as
provisioning. Resource collection uses Docker Engine API v1.44 and the
organization's PostgreSQL database. [Docker stats fields](https://docs.docker.com/reference/api/engine/version/v1.44/#tag/Container/operation/ContainerStats)

Read the placement's lifecycle generation from `GET /v1/tenants/trial-a`. Use
that generation and a fresh sample key when taking an observation.

~~~sh
curl --silent --show-error --unix-socket "$socket_dir/control.sock" \
  --header "@$policy_dir/operator.header" --header 'Content-Type: application/json' \
  --header 'Idempotency-Key: usage-trial-a-001' \
  --data '{"expected_generation":0}' \
  http://localhost/v1/tenants/trial-a/usage

curl --silent --show-error --unix-socket "$socket_dir/control.sock" \
  --header "@$policy_dir/operator.header" \
  http://localhost/v1/tenants/trial-a/usage
~~~

An exact replay by the same operator returns the saved observation. A changed
request under that key or a stale generation returns `409`. The GET returns
up to 50 observations newest first. Pass its decimal-string `next_before` as
`?before=` to read the next page. The history is available after suspension
and deletion. Collection is available while the placement is active or suspended.

An `observed` entry contains the PostgreSQL database size and per-container
CPU time and memory use. CPU and byte values use decimal strings. Memory is
the Docker cgroup reading at the recorded time. Database bytes measure the
PostgreSQL database itself. A suspended placement can still report its
running database, while the stopped API and worker report their state.

The optional `cpu_interval` reports the CPU difference from the previous
sample, in nanoseconds, by service and in total. It requires the same
placement generation and process instances, increasing observation times and
nondecreasing counters. A restart, a gap or a reset starts a new baseline.
The `unavailable` entry records a failed or unverifiable observation with no
resource counters. The controller returns `503` if a lifecycle action holds
the registry lock. Retry with the same key.

Use the saved measurements to inspect resource use by tenant. Memory and
database bytes are point readings. The tariff workflow below uses measured CPU
intervals for a local estimate.

## Turn on regular collection and the local panel

Add `--usage-interval-seconds 60` to `provider_api.py serve` to sample active
and suspended installations. Each sample records its scheduled interval and
actual observation time. Restarting the controller in the same interval
reuses the saved sample. The next sample records missed intervals when
collection resumes. A missed interval starts a fresh CPU baseline.

Issue a separate read-only browser credential. This example gives the operator
an overview of all installations and provider-wide allocation. Use
`--tenant trial-a --allow overview_read` for one customer.

~~~sh
python3 scripts/provider_api.py keygen \
  --principal panel-view --tenant '*' --allow overview_read --allow capacity_read \
  --out "$policy_dir/panel.header"
~~~

Add the resulting credential entry to the private policy as described above.
Start the controller with the same registry, policy and image, plus
`--panel-port 8765 --usage-interval-seconds 60`. Open `http://127.0.0.1:8765/`
on the operator host. The browser asks for the principal (`panel-view`) and
the credential value after `Bearer` in the private header file. The panel
serves in English or Russian according to the browser language. Use **Refresh**
to load the latest saved readings and **Recent samples** to see gaps.

The browser listener binds to IPv4 loopback. Lifecycle commands continue to
use the authenticated Unix API. A tool can read the same overview with
`GET /v1/overview` on that socket. It takes `?after=` with the previous page's
`next_after` tenant reference. Provider-wide allocation requires the separate
all-tenant `capacity_read` permission.

## Estimate CPU charges and record adjustments

Use an all-tenant credential with `tariff_read` to read `GET /v1/tariffs` and
`tariff_write` to publish a version with `POST /v1/tariffs`. The request takes
an `Idempotency-Key`. Use `expected_version` zero for the first tariff and the
current version for later changes. The following JSON uses an example rate.

~~~json
{"expected_version":0,"cpu_microusd_per_hour":"3600000"}
~~~

The controller binds each new observation to the tariff then in effect. An
interval is priced when both saved observations carry the same tariff. The
measured interval stays available if it spans a tariff change, and rating it
returns `tariff_boundary`. A historical observation taken before the first
tariff remains unpriced. An unavailable observation or a fresh baseline
returns `usage_interval_unavailable`.

Use `billing_rate` for `POST /v1/tenants/{tenant}/charges` with the exact
organization ID and sequence from `GET /v1/tenants/{tenant}/usage`. The
operator supplies an `Idempotency-Key` with each request.

~~~json
{"operation":"rate_sample","organization_id":"org_…","sample_sequence":"12"}
~~~

Repeating the same sample, including under another key, returns its original
charge entry. Each successful key remains bound to the request and operator.
The entry retains the two sample references, measured CPU, price version and
rate. `amount_numerator` divided by `amount_denominator` gives exact micro-USD.
The total is rounded once to micro-USD with half-up rounding.

Use `billing_adjust` on the same endpoint to append a signed integer
`delta_microusd` and a reason. Take `charge_id` from the original charge.
The charge starts at revision zero and each adjustment advances its revision.
The resulting exact charge must stay at or above zero. The original entry
stays in history.

~~~json
{"operation":"adjust_charge","organization_id":"org_…","charge_id":"chg_…","expected_revision":0,"delta_microusd":"-7","reason":"Reviewed CPU charge adjustment"}
~~~

Use `billing_read` for `GET /v1/tenants/{tenant}/charges`. The response includes
the local estimate, its last ledger sequence and up to 50 entries. Use the
returned `next_before` for earlier entries. An entry carries the balance at its
own sequence so a later adjustment leaves the earlier calculation available.

## Compare a signed external statement

The local controller compares a signed CPU total with the saved estimate at
one ledger entry. To enable recording, run it with OpenSSL 3 on the operator
host and add `--statement-policy /absolute/private/path/statement-trust.json`.
Keep the trust file owner-only in a private directory. Add one record for each
exact tenant, organization, issuer and signing key. Use the padded standard
base64 encoding of the 32-byte raw Ed25519 public key.

~~~json
{
  "version": 1,
  "signers": [{
    "tenant": "trial-a",
    "organization_id": "org_0123456789abcdef0123456789abcdef",
    "issuer": "supplier-test",
    "key_id": "key-1",
    "public_key": "<base64 public key>"
  }]
}
~~~

Use `reconciliation_record` for `POST /v1/tenants/{tenant}/reconciliations`.
Select the sequence and entry ID from `GET /v1/tenants/{tenant}/charges`.
The issuer signs the total for this installation and cutoff in whole
micro-USD. A test request has this shape:

~~~json
{
  "statement": {
    "version": 1,
    "tenant": "trial-a",
    "organization_id": "org_0123456789abcdef0123456789abcdef",
    "issuer": "supplier-test",
    "key_id": "key-1",
    "statement_id": "test-2026-11-11",
    "through_sequence": "12",
    "ledger_entry_id": "chg_0123456789abcdef0123456789abcdef",
    "currency": "USD",
    "amount_microusd": "108"
  },
  "signature": "<base64 signature>"
}
~~~

Sign the ASCII bytes `runverge-provider-statement-v1\n` followed by the
statement object encoded as compact JSON with keys sorted lexically. Use a
single line-feed byte after the domain text and no trailing bytes after the
JSON. The Ed25519 signature is 64 bytes in padded standard base64. On replay,
the same signed source returns its original receipt. The tenant,
organization, issuer and statement ID together identify the source. Changed
signed evidence under that identity returns `statement_replay_conflict`.
Recording and replay both require a currently trusted key.

Use `reconciliation_read` for `GET /v1/tenants/{tenant}/reconciliations`.
Each receipt includes the signed statement, public key and digests, the
immutable estimate, and the difference computed as statement amount minus
estimate. The result is `matched` or `discrepancy`. Use `next_before` to
page through older receipts. Reconciliation leaves the charge and adjustment
history intact.

Add `reconciliation_read` to a separate panel credential to display the last
comparison for its installations. Add `billing_read` to display the current
CPU estimate. The comparisons have been exercised with a synthetic supplier
and are read-only in the panel. Cloud invoice import and issuance are separate
operations.
