# GitHub Actions failure intake

The local development candidate can open one RunVerge task when a configured GitHub Actions workflow fails. The task contains the run link, branch and commit. It asks for a summary of the event and the log evidence needed to diagnose it. The resulting draft appears in Workspace under **Needs attention**.

## Prepare an agent and service account

1. Publish a dedicated, single-model RunVerge agent with an empty tool list. Record its ID and version.
2. In **Service accounts**, create a dedicated account with role `member` in the target organization. Enable service access in the organization login policy if it is off.

For the Linux organization bundle, follow the [Compose setup](#enable-the-receiver-in-the-organization-bundle).
For a native installation, issue a key with `platform issue-service-token` and
role ceiling `member`, and generate a random webhook secret with
`openssl rand -hex 32`. Save an owner-only receiver configuration using the
key and webhook secret. Replace the placeholders below.

```json
{
  "organization_id": "ORG_ID",
  "service_token": "SERVICE_TOKEN_FROM_PRIVATE_FILE",
  "webhook_secret": "RANDOM_64_CHARACTER_HEX_SECRET",
  "repository": "OWNER/REPOSITORY",
  "repository_id": 123,
  "workflow_id": 456,
  "branch": "main",
  "agent_id": "AGENT_ID",
  "agent_version": 1,
  "budget_microusd": 1000,
  "max_per_hour": 5
}
```

For the Linux organization bundle, use the [Compose steps below](#enable-the-receiver-in-the-organization-bundle). For a native installation, start `platform serve --github-ci-config /private/path/ci.json` with the installation's TLS settings. With `--trusted-tls-proxy`, bind the application to loopback and configure the proxy to expose only `POST /hooks/github/ci` for this integration. Keep the proxy's request deadline within GitHub's webhook deadline. Configure a repository webhook for **Workflow runs**, with content type `application/json` and the same secret. [GitHub webhook setup](https://docs.github.com/en/webhooks/using-webhooks/creating-webhooks) · [GitHub signature verification](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries)

The receiver accepts completed runs with conclusion `failure` or `timed_out` from a push on the configured branch and repository, with the configured workflow ID. It considers the signed run timestamp recent for 24 hours, with five minutes of future clock tolerance. An exact run attempt can create one task per RunVerge organization. An explicit GitHub rerun with a new attempt number can create a new task. The service actor, pinned agent version, one RunVerge attempt, per-task budget, organization limits and configured rolling hourly cap apply before model execution. New tasks have a one-hour lifetime to leave time for a separate reviewer. The model connection still bounds request duration.

For several connections in a native installation, pass
`--github-ci-sources /private/path/receivers` to `platform serve`.
Save one private JSON file per connection, such as `billing.json`, in that
directory. Each file uses the receiver fields above and belongs to the API
process user with mode 0600. Each connection has its own webhook secret and
intake key. Expose the exact named paths, such as `POST /hooks/github/ci/billing`,
through your HTTPS ingress. The optional `--github-ci-config` file continues to
serve the existing `/hooks/github/ci` path.

Successful admission and duplicate deliveries return an empty `202`. Ignored events return `204`. An expired or revoked service key returns `403`. An unavailable store or exhausted admission limit returns `503`. Review delivery failures in GitHub and redeliver after resolving the cause. [Handling failed deliveries](https://docs.github.com/en/webhooks/using-webhooks/handling-failed-webhook-deliveries)

## Enable the receiver in the organization bundle

Start the organization and sign in as owner first. Save the following selection
as `ci-workflow.json` with your organization, service account and published
agent IDs. Use the exact branch to watch and the filename in the repository's
`.github/workflows` directory.

~~~json
{
  "organization_id": "ORG_ID",
  "service_principal_id": "SERVICE_ACCOUNT_ID",
  "repository": "OWNER/REPOSITORY",
  "workflow": "ci.yml",
  "branch": "main",
  "agent_id": "AGENT_ID",
  "agent_version": 1,
  "budget_microusd": 1000,
  "max_per_hour": 5
}
~~~

From the unpacked bundle, resolve the repository and workflow IDs. For a
private repository, add `--actions-read-token-file` with a private file
containing a token scoped to that repository with **Actions: Read**.
Save the resulting profile for setup, retries and intake-key rotation.
[GitHub workflow lookup](https://docs.github.com/en/rest/actions/workflows?apiVersion=2026-03-10#get-a-workflow)

~~~sh
python3 scripts/organization_github_ci.py --resolve-profile ci-workflow.json > ci-profile.json
~~~

If you already know the numeric IDs, use `repository_id` and `workflow_id`
in place of `workflow` and pass that profile directly to setup.

Run this command from the unpacked bundle. Set `SETTINGS` to the private
directory created by organization setup or retained by the in-place
update helper. Keep any original Compose files referenced by the saved
environment available.

~~~sh
python3 scripts/organization_github_ci.py --directory "$SETTINGS" --profile ci-profile.json
~~~

The helper issues the intake key, generates the webhook secret, enables
the saved Compose profile and waits for the API and worker. Use the secret
from the printed `webhook_secret_file` path when creating the webhook in
GitHub. The URL is the reachable HTTPS ingress plus `/hooks/github/ci`.
Keep the other Workspace routes on the team's private network.

For a first setup with log reads or approved comment publishing, add
`--actions-read-token-file` or `--comment-token-file` with the path to a
private file containing the corresponding GitHub token. The comment option
also registers the publication tool. Keep using the saved `compose.env` for
subsequent commands. After an interrupted setup, repeat the same command
with the same inputs to reuse its saved key and configuration.

### Connect another repository

Resolve a profile for the additional repository and workflow the same way.
Use the same organization ID and hourly CI task limit if both repositories
belong to the same team. The hourly limit covers the organization's combined
CI tasks. Each connection has its own agent version, per-task budget and
webhook secret.

~~~sh
python3 scripts/organization_github_ci.py --directory "$SETTINGS" \
  --source billing --profile billing-ci-profile.json
~~~

Use a distinct name for each connection. This installation supports up to 16
named connections. Use the printed secret file and webhook path when setting
up **Workflow runs** for that repository. For `billing`, the path is
`/hooks/github/ci/billing`. An existing unnamed connection continues to
receive events at `/hooks/github/ci`.

Pass the optional read and comment token files for the selected repository
when activating that connection. RunVerge registers a separate comment tool
for each named connection configured with a comment token. The team reviews
drafts from all its repositories under **Needs attention**. The comment tool
checks the exact repository and commit before publication.

### Replace the intake key

The setup command reports the intake key's ID and expiration time. Use its
ID, or find the current ID in **Service accounts**, and run from the
unpacked organization bundle:

~~~sh
python3 scripts/organization_github_ci.py --directory "$SETTINGS" --profile ci-profile.json \
  --rotate-intake-key "$CURRENT_KEY_ID"
~~~

The command verifies the current intake key, issues a replacement, recreates
the API and waits for readiness. It revokes the previous key after checking
that the running container has the replacement file and that the new key has
active access to the service account. The webhook secret, worker credential and
existing tasks stay in place. A single-API installation may briefly interrupt
webhook delivery during recreation. If setup is interrupted, repeat the same
command with the same key ID and inputs.

For a named connection, add the same `--source` value to the rotation
command. It verifies the selected receiver's file and replaces that intake key.

The key lifetime defaults to 3600 seconds. Set `--ttl-seconds` at setup or
rotation within the organization's policy. A key that reaches its expiry time
stops admitting new events. The replacement receipt contains the new ID and
expiration time.

### Rotate GitHub credentials

For a replacement Actions log-read credential, update `actions_read_token`
in `$SETTINGS/github-ci/receiver.json`, which must remain mode 0600 and owned
by container UID 10001. For a replacement comment credential, update
`$SETTINGS/github-ci/comment.env` with `PLATFORM_TOOL_KEY_GITHUB_CI_COMMENT=...`
and mode 0600. Recreate the corresponding service to load the replacement.

~~~sh
docker compose --env-file "$SETTINGS/compose.env" up --no-build --wait --force-recreate api
~~~

Use `worker` in that command when replacing the comment credential.

For a named connection, the receiver is
`$SETTINGS/github-ci-sources/receivers/<source>.json`. Its comment credential
is in `$SETTINGS/github-ci-sources/comment.env`, alongside credentials for
the other named connections. Edit only the variable for the selected source.
For `billing`, it is `PLATFORM_TOOL_KEY_GITHUB_CI_COMMENT_BILLING`.
Source names use uppercase letters and underscores in the variable name.
Keep the receiver and credential file private, then recreate the corresponding
service as above.

## Include log evidence

Add `"actions_read_token"` to the private configuration to enable log reads. Use a GitHub App installation token or a fine-grained personal access token restricted to the selected repository with **Actions: Read**. The agent must use a RunVerge local unmetered model connection with a loopback endpoint. The receiver checks the agent, model and hourly limit before fetching evidence, and repeats admission checks before creating the task. Replay of an existing task skips the fetch. Log reads are paced per receiver process.

RunVerge checks the repository, workflow, run attempt and commit against the GitHub API. It then requests the log archive for that exact attempt. Temporary archive downloads use an allowed public HTTPS host with no API authorization header. The current host policy accepts Azure Blob and GitHub Actions archive subdomains. A mismatch in the run metadata, a rejected Actions credential or an unexpected archive destination returns `503`. The receiver keeps the fetch within the webhook request deadline. [GitHub Actions workflow run and log endpoints](https://docs.github.com/en/rest/actions/workflow-runs#download-workflow-run-attempt-logs)

When GitHub confirms the run and its archive is missing, exceeds the size limit or contains no usable error marker, RunVerge creates one task with the verified run details and records that log evidence is unavailable. The draft asks the reviewer to check the log before drawing a conclusion. Workspace shows the warning and links to the exact attempt. Redelivery leaves the same task and history in place. Publishing a comment still requires separate approval and dispatch.

Only a bounded excerpt and a file digest enter the task. The excerpt includes a nearby command heading when available and ends before the next step. The agent receives a short format for what the log shows, what remains unknown and what to inspect next. Workspace checks citations against the saved lines. The `#L…` references identify source-file lines inside RunVerge. The excerpt remains visible to users with access to the task. Credential-like lines are filtered heuristically. Enable this mode for repositories whose logs can be shown to those users.

Without `actions_read_token`, the receiver uses metadata. Current log verification uses a synthetic GitHub peer and local model endpoint.

## Publish the reviewed draft on its commit

For a manual setup, install the optional comment tool for the same repository
on the trusted RunVerge host. The Compose helper's comment option installs it
as part of first setup.

```sh
platform install-github-ci-comment --organization ORG_ID --repository OWNER/REPOSITORY \
  --credential-environment PLATFORM_TOOL_KEY_GITHUB_CI_COMMENT
```

Set that variable privately on the worker to a repository-scoped GitHub credential that can read the workflow run and create a commit comment. The credential reference is installed separately from the intake token. The tool posts on the commit identified by the workflow run. [Read a workflow run](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run) · [Create a commit comment](https://docs.github.com/en/rest/commits/comments#create-a-commit-comment)

1. Open the draft in Workspace and finish any edits before preparing the action. In **Actions**, select the GitHub CI comment tool. For new CI tasks, Workspace fills the attempt, commit and exact draft text from the current snapshot.
2. Review the arguments. A different authorized person approves the exact text and destination. A separate explicit dispatch is required.
3. The worker checks the latest attempt for the same run before starting the POST. A changed attempt, mismatched commit or unavailable check withholds the comment. The GitHub read and write are separate operations, so a rerun can still begin between them.
4. If GitHub returns a matching receipt, RunVerge records the commit comment reference. If the response is lost or differs, use the existing reconciliation flow. One task has one publication occurrence, including after an uncertain outcome.

The action and review of the draft are separate records. Review the full proposed comment before sending it, including any information copied from the log.
