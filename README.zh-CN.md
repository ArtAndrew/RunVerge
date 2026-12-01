# RunVerge

**一个可自行部署的智能体工作台，适合需要分派任务、核对 AI 草稿并共同审批的团队。**

为重复性工作发布一个智能体，设定预算，再指定审核人。每项任务都保留原始资料、草稿、修改记录和对应版本的审核决定。开发者也可以通过 API 创建智能体和提交任务。

[0.14.0-dev.beta1-organization.18](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

## 两人试用：采购人员与审核人

采购人员要买 80 个支架，含运费预算为 **1,250 欧元**。根据示例中的两份报价，可以核实以下信息。

| 供应商 | 报价中可以确定的信息 | 仍需确认 |
| --- | --- | --- |
| Alder | 80 × 15 欧元 = 1,200 欧元，不含运费。 | 运费是否在 50 欧元以内？ |
| Birch | 80 × 16 美元 = 1,280 美元，含运费。 | 采购部门采用什么汇率换算成欧元？ |

可以使用内置示例、粘贴条款，或导入 UTF-8 文本（TXT、CSV、TSV、Markdown）。任务说明和两份报价合计最多 16 KiB。对于 PDF 或 Excel 报价，可以复制相关行。智能体生成比较草稿后，把保存的版本发给同事。同事可以对照原文核实数据，接受草稿或要求修改。接受后可下载文档和审批记录。下次比较报价时可以继续使用同一智能体。 [示例报价与参考答案](examples/supplier-offers/README.md) · [试运行结果](docs/PILOT-RESULTS.md)

若导入的文件中没有可核对的引文，审核人会看到文件名，并可在价格表中补上遗漏的供应商。

![任务、草稿、指定审核人、审核和记录决定](docs/images/zh-CN/workflow.svg)

## 在 Linux 上启动试用环境

Linux 下载 — [AMD64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-amd64.tar.gz) · [ARM64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-arm64.tar.gz) · [SHA256SUMS](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/SHA256SUMS)

下载适合服务器的 AMD64 或 ARM64 安装包，核对 SHA-256 后解压。在解压目录中运行下面的命令。需要 Docker Engine、Docker Compose 和 Python 3。

```sh
python3 scripts/pilot_start.py
```

启动程序会在本机地址打开 Workspace，使用 CPU 运行 Qwen，并显示采购人员、审核人和所有者各自登录文件的位置。首次运行需下载约 986 MB 的模型权重及容器镜像。远程试用可通过 SSH 隧道连接；供员工使用时可部署 HTTPS 和 OIDC 企业登录。

[试用指南](docs/SUPPLIER-PILOT.md) · [企业安装](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [服务提供商运维](docs/PROVIDER-API.md)

## RunVerge 提供什么

除智能体运行环境外，RunVerge 还提供员工登录、智能体发布、任务预算、版本历史和审核分派。可以使用单个智能体，也可以由两个智能体负责起草和复核。最终由同事审批。Workspace 分开显示已确认的费用和仍需核对的请求。

![任务预算、已确认费用和待核对金额](docs/images/zh-CN/execution-controls.svg)

![智能体框架与 RunVerge 团队流程](docs/images/zh-CN/starting-points.svg)

比较完两份报价后，下次采购时你还会用这个智能体吗？欢迎告诉我们哪一步审核最费时间。 [GitHub Discussions](https://github.com/ArtAndrew/RunVerge/discussions)

## 开发接口

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [MCP 适配器](docs/MCP-ADAPTER.md)

供测试数据试用的预览版。 服务端和 Workspace 使用 [ELv2](LICENSE) 许可证。客户端 SDK 和示例使用 [Apache 2.0](packages/python-sdk/LICENSE) 许可证。
