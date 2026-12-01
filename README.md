# RunVerge

**A self-hosted agent workspace for teams that review and sign off on AI-assisted work.**

Give employees a reusable agent, a budget and a reviewer. Each task keeps the original material, the agent’s draft, any corrections and the decision on the exact version the reviewer saw. A developer can also create agents and submit tasks through the API.

[0.14.0-dev.beta1-organization.18](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

## Try it with a buyer and a reviewer

A buyer has two quotes for 80 brackets and a delivered budget of **EUR 1,250**. Here is what a reviewer should be able to establish from the sample.

| Offer | What the terms establish | What to ask |
| --- | --- | --- |
| Alder | 80 × EUR 15 = EUR 1,200 before freight. | Will freight cost EUR 50 or less? |
| Birch | 80 × USD 16 = USD 1,280 delivered. | Which USD/EUR rate does purchasing use? |

Use the built-in example, paste the quote terms, or import UTF-8 text (TXT, CSV, TSV or Markdown). The brief and both quotes share a 16 KiB limit. For PDF or Excel quotes, copy the relevant rows. The agent drafts the comparison. Send its saved version to a colleague, who can check each figure against the source, accept the draft or return it with a correction. Download the accepted document and the approval record. Use the same agent for the next pair of quotes. [Sample inputs and answer key](examples/supplier-offers/README.md) · [Pilot result](docs/PILOT-RESULTS.md)

If an uploaded file has no matching quote, the reviewer sees its name and can check the missing supplier in the price worksheet.

![Task, draft, assignment, review and saved decision](docs/images/workflow.svg)

## Run the pilot on Linux

Linux downloads — [AMD64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-amd64.tar.gz) · [ARM64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-arm64.tar.gz) · [SHA256SUMS](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/SHA256SUMS)

Download the AMD64 or ARM64 archive for your server, check its SHA-256 and unpack it. From that directory run one command. You need Docker Engine, Docker Compose and Python 3.

```sh
python3 scripts/pilot_start.py
```

The launcher starts Workspace on loopback with a local Qwen CPU model and prints the location of separate sign-in files for the buyer, reviewer and owner. The first run downloads about 986 MB of weights plus the required container images. For a remote pilot use an SSH tunnel. For employee access use the HTTPS and OIDC installation.

[Try the pilot](docs/SUPPLIER-PILOT.md) · [Install for an organization](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Provider operations](docs/PROVIDER-API.md)

## Where the harness fits

RunVerge ships the parts a team would otherwise have to connect around an agent framework: sign-in, published agents, task execution, budgets, version history and review assignments. You can run one agent or a writer-and-reviewer pair. A colleague makes the final decision. Workspace shows confirmed costs and unresolved requests separately.

![Task budget, confirmed cost and unresolved charges](docs/images/execution-controls.svg)

![Agent frameworks and the RunVerge team workflow](docs/images/starting-points.svg)

After your first two quotes, would you use the same agent for the next pair? Tell us which check took the most time. [GitHub Discussions](https://github.com/ArtAndrew/RunVerge/discussions)

## Developer interfaces

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [MCP adapter](docs/MCP-ADAPTER.md)

Preview for pilots with test data. Server and Workspace use [ELv2](LICENSE). Client SDKs and examples use [Apache 2.0](packages/python-sdk/LICENSE).
