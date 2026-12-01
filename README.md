# RunVerge

**A self-hosted workspace for teams that give agents tasks and review what comes back.**

[**0.14.0-dev.beta1-organization.15 · Downloads and release notes**](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.15) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

![Task, draft, assignment, review and saved decision](docs/images/workflow.svg)

Give an agent source material and a task. Send its saved draft to a colleague. They open it in **Assigned to me**, then accept it or ask for changes. Both the draft and the decision stay in the task history.

## Run it on Linux

Choose the archive for your Linux server (AMD64 or ARM64). Check its SHA-256, unpack it and prepare your HTTPS certificate and OIDC client. The installer uses Docker Compose and Python 3.

[Install and sign in](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Provider operations](docs/PROVIDER-API.md)

## Try it with a colleague

Compare two supplier offers. One person gives the agent the terms, then assigns its draft to a colleague who checks the prices and delivery dates and accepts it or asks for a correction.

[Try it with a colleague](examples/supplier-offers/README.md)

An owner can set the local Qwen CPU model to 256 or 1024 output tokens for new tasks. Changing the setting keeps earlier drafts and review decisions intact. [Choose how long the local model can answer](docs/LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team)

## Who it is for

Operations teams drafting announcements or procedures, engineering teams reviewing AI-generated work, and developers who want a usable internal workspace with an API. Start with one recurring task that somebody on your team already checks.

## What RunVerge handles

- A named reviewer decides on one saved draft. A new draft has its own assignment.
- A request for changes saves the feedback. Starting another model attempt requires a separate confirmation.
- Task budgets, recorded costs and unresolved charges are visible separately. The reviewer checks the draft against the source material.

![Task budget, confirmed cost and unresolved charges](docs/images/execution-controls.svg)

## How it fits alongside other tools

LangChain, LangGraph, Deep Agents and DeepSeek Harness give you ways to build or customize agents. RunVerge starts at the team workflow. It ships the Workspace, task history, named review and a Linux deployment profile.

![Agent frameworks and the RunVerge team workflow](docs/images/starting-points.svg)

## Developer interfaces

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [MCP adapter](docs/MCP-ADAPTER.md)

This is a development preview for test data. The team workflow was exercised on Linux ARM64. An AMD64 archive is also available.

## License

The server and Workspace use ELv2. The client SDKs and examples use Apache 2.0.
