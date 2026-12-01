# Compare two supplier offers with a colleague

A buyer sends two quotes to a published agent. A colleague checks the draft against the submitted terms and records a decision. Start with the fictional offers. The same agent can handle the next pair of quotes.

## Start Workspace

Use a Linux AMD64 or ARM64 host with Docker Engine, Docker Compose v2 with `up --wait`, Python 3 and access to the local Docker socket. Allow 4 GB of free memory and several GB of disk space. Download the corresponding **organization-linux** archive and **SHA256SUMS** from the [release](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18). Use a fresh download directory for the chosen archive and its checksums.

```sh
version=0.14.0-dev.beta1-organization.18
case "$(uname -m)" in x86_64) arch=amd64 ;; aarch64|arm64) arch=arm64 ;; *) exit 1 ;; esac
bundle="runverge-${version}-organization-linux-${arch}"
sha256sum --ignore-missing --check SHA256SUMS &&
tar -xzpf "$bundle.tar.gz" &&
cd "$bundle" &&
python3 scripts/pilot_start.py
```

Check that the checksum output names your selected archive and says **OK**. The first launch pulls PostgreSQL, llama.cpp and the downloader image, then downloads and verifies 986,048,512 bytes of Qwen2.5 1.5B weights. The model runs on the CPU. You can reuse the matching model blob with `--model-file /path/to/cached.gguf`. To run a separate trial on the same host, choose its own name and port, for example `--name purchasing --port 8081`.

## Try the two roles

1. Open the Workspace URL printed by the launcher. For a remote server, each participant can use `ssh -L 8080:127.0.0.1:8080 user@server` on their own computer and open `http://127.0.0.1:8080`. Keep the service on loopback. For a shared organization deployment use [HTTPS and OIDC sign-in](ORGANIZATION-BUNDLE.md#install-and-sign-in). For structured comparisons on the bundled corporate Qwen model, the owner can [select the 1,024-token response limit](LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team) before the first task. The local trial already uses 1,024.
2. The launcher prints a private directory on the Linux host. The buyer and reviewer each need the `organization_id` and `token` from **their own** sign-in file. Give each person only their own credentials through a private channel. The owner file is for administration. Trial member tokens expire after 24 hours. Restarting keeps existing identities and the recorded work. For a longer trial, use employee sign-in. On one computer, open separate browser profiles for the two roles.
3. As the buyer, select **Compare two supplier offers**. Use **Supplier offer comparison**, choose the example in the task form or insert your own TXT, CSV, TSV or Markdown files, and create the task. Include the quantity, budget, deadline and the terms of both offers. The entire task description, including the imported text and file names, has a 16 KiB UTF-8 limit. For PDF or spreadsheet quotes, paste the relevant rows. Keep excerpts short enough for the selected model.
4. When a draft arrives, assign **Pilot reviewer** and copy the review link. The colleague signs in with the reviewer file and opens that link or the item in **Assigned to me**. Check exact quotes, quantities, original currencies and the delivered price. The worksheet can calculate a total using values you enter. If freight or the exchange rate is missing, record the outstanding question.
5. The reviewer accepts the saved version or requests a specific correction. If changes are requested, the buyer can submit a manual revision. Assign the new version for review. After acceptance, download the accepted document and the JSON approval record. Open the same published agent for the next pair.

The [examples and answer key](../examples/supplier-offers/README.md) include a missing freight quote, competing delivery windows and conflicting payment terms. A small local model can misread dates or prices. The source and worksheet let the reviewer catch errors before approving the purchase comparison.

## Pause and return

Run the stop command printed by the launcher from the unpacked bundle directory. The Compose volumes keep drafts and decisions. Start again with the same bundle, name and port to reopen the trial. Keep the unpacked directory and the private sign-in files while testing. Named employee accounts and corporate sign-in are covered in the [organization guide](ORGANIZATION-BUNDLE.md).
