# RunVerge

**一套自托管团队工作台，用来给智能体分配任务、审核结果并保留记录。**

[**0.14.0-dev.beta1-organization.15 · 下载与版本说明**](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.15) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

![任务、草稿、指定审核人、审核和记录决定](docs/images/zh-CN/workflow.svg)

把任务和参考资料交给智能体。草稿保存后，指定一位同事审核。同事可以在**分配给我的审核**中打开草稿，接受结果或提出修改意见。草稿和决定都会留在任务历史中。

## 在 Linux 上安装

选择适合 Linux 服务器的安装包（AMD64 或 ARM64），核对 SHA-256 后解压。安装需要 Docker Compose、Python 3、HTTPS 证书和用于企业登录的 OIDC 客户端。

[安装与首次登录](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [服务提供商运维指南](docs/PROVIDER-API.md)

## 和同事一起试用

比较两家供应商的报价。一位同事把报价条款交给智能体，再将生成的草稿分配给另一位同事。审核人对照原文核实价格和交付日期，然后接受结果或要求修改。

[和同事一起试用](examples/supplier-offers/README.md)

组织所有者可以将本地 CPU 版 Qwen 的输出上限设为 256 或 1024 个 token。新设置对新任务生效，之前的草稿和审核决定都会保留。 [设置本地模型的回复长度](docs/LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team)

## 适用团队

适合起草通知和流程的运营团队、审核 AI 产出的技术团队，以及需要带 API 的内部工作台的开发者。可以从一项已经有人负责审核的重复任务开始。

## RunVerge 如何管理任务

- 指定的审核人针对已保存的草稿作出决定。新的草稿可以重新指定审核人。
- 修改请求会保留反馈。再次运行模型需要单独确认。
- 任务限额、已确认费用和待核对金额分别显示。审核人根据参考资料核对草稿。

![任务预算、已确认费用和待核对金额](docs/images/zh-CN/execution-controls.svg)

## 与其他工具如何配合

LangChain、LangGraph、Deep Agents 和 DeepSeek Harness 提供构建和定制智能体的工具。RunVerge 提供团队工作台、指定审核、任务历史和 Linux 部署流程。

![智能体框架与 RunVerge 团队流程](docs/images/zh-CN/starting-points.svg)

## 开发者接口

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [MCP 适配器](docs/MCP-ADAPTER.md)

这是供测试数据使用的开发预览版。团队协作流程已在 Linux ARM64 上验证，同时提供 AMD64 安装包。

## 许可证

服务端和 Web 工作台使用 ELv2。客户端 SDK 和示例使用 Apache 2.0。
