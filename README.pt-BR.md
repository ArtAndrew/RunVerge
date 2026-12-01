# RunVerge

**Um ambiente de agentes hospedado no seu servidor para equipes que revisam e aprovam o trabalho feito com IA.**

Publique um agente para uma tarefa recorrente, defina o orçamento e escolha quem vai revisar. Cada tarefa guarda o material original, o rascunho, as correções e a decisão sobre a versão revisada. Desenvolvedores também podem criar agentes e enviar tarefas pela API.

[0.14.0-dev.beta1-organization.18](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

## Experimente com um comprador e um revisor

Há duas propostas para 80 suportes e um orçamento de **EUR 1.250** com frete. Veja o que a equipe consegue verificar nos documentos de exemplo.

| Fornecedor | O que consta na proposta | O que perguntar |
| --- | --- | --- |
| Alder | 80 × EUR 15 = EUR 1.200 antes do frete. | O frete vai custar até EUR 50? |
| Birch | 80 × USD 16 = USD 1.280 com frete. | Qual taxa de câmbio o setor de compras adota? |

Use o exemplo, cole as condições ou importe texto UTF-8 (TXT, CSV, TSV ou Markdown). O pedido e as duas propostas têm um limite total de 16 KiB. Para cotações em PDF ou Excel, copie as linhas relevantes. O agente prepara a comparação. Envie a versão salva a um colega, que pode conferir os valores nos originais e aprovar ou pedir uma correção. Baixe o documento aceito e o registro de aprovação. O agente fica pronto para a próxima cotação. [Propostas de exemplo e respostas](examples/supplier-offers/README.md) · [Resultado do teste](docs/PILOT-RESULTS.md)

Se nenhuma citação corresponder a um arquivo importado, o revisor verá o nome do arquivo e poderá incluir o fornecedor que faltou na conferência de preços.

![Tarefa, rascunho, designação, revisão e decisão salva](docs/images/pt-BR/workflow.svg)

## Instalar o piloto no Linux

Downloads para Linux — [AMD64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-amd64.tar.gz) · [ARM64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-arm64.tar.gz) · [SHA256SUMS](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/SHA256SUMS)

Baixe o arquivo AMD64 ou ARM64 do seu servidor, confira o SHA-256 e descompacte-o. Execute o comando nessa pasta. Você precisa do Docker Engine, do Docker Compose e do Python 3.

```sh
python3 scripts/pilot_start.py
```

O piloto abre o Workspace no endereço local com o Qwen em CPU e indica os arquivos de acesso do comprador, do revisor e do proprietário. A primeira execução baixa cerca de 986 MB de pesos e as imagens de contêiner. Para testar em um servidor remoto, use um túnel SSH. Para funcionários, há a instalação com HTTPS e OIDC.

[Testar o piloto](docs/SUPPLIER-PILOT.md) · [Instalar para uma organização](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Operação pelo provedor](docs/PROVIDER-API.md)

## O que o RunVerge oferece

Além da execução dos agentes, o RunVerge inclui login, publicação de agentes, orçamentos, histórico de versões e atribuição de revisões. Um agente pode trabalhar sozinho ou em dupla, com um redator e um revisor. A decisão final é de um colega. O Workspace mostra separadamente as despesas confirmadas e os pedidos que aguardam conciliação.

![Orçamento, gasto confirmado e valores em conciliação](docs/images/pt-BR/execution-controls.svg)

![Frameworks de agentes e fluxo de equipe do RunVerge](docs/images/pt-BR/starting-points.svg)

Depois de comparar duas propostas, você usaria o agente na próxima compra? Conte qual conferência tomou mais tempo. [GitHub Discussions](https://github.com/ArtAndrew/RunVerge/discussions)

## Interfaces de desenvolvimento

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [Adaptador MCP](docs/MCP-ADAPTER.md)

Versão preliminar para pilotos com dados de teste. Servidor e Workspace usam [ELv2](LICENSE). SDKs de cliente e exemplos usam [Apache 2.0](packages/python-sdk/LICENSE).
