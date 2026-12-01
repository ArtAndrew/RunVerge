# RunVerge

**Um espaço de trabalho no seu servidor para equipes que delegam tarefas a agentes e revisam os resultados.**

[**0.14.0-dev.beta1-organization.15 · Downloads e notas da versão**](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.15) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

![Tarefa, rascunho, designação, revisão e decisão salva](docs/images/pt-BR/workflow.svg)

Passe a tarefa e os materiais ao agente. Assim que ele salvar um rascunho, designe um colega para revisar. A pessoa encontra o rascunho em **Atribuídas a mim** e pode aceitar ou pedir ajustes. O rascunho e a decisão ficam no histórico.

## Instalação no Linux

Escolha o arquivo para o seu servidor Linux (AMD64 ou ARM64), confira o SHA-256 e descompacte-o. Você vai precisar do Docker Compose, do Python 3, de um certificado HTTPS e de um cliente OIDC.

[Instalação e primeiro acesso](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Operação do serviço pelo provedor](docs/PROVIDER-API.md)

## Experimente com um colega

Compare duas propostas de fornecedores. Uma pessoa passa as condições ao agente e encaminha o rascunho a um colega. Ele confere preços e prazos nos documentos originais e aceita o resultado ou pede uma correção.

[Experimente com um colega](examples/supplier-offers/README.md)

O proprietário da organização pode definir um limite de 256 ou 1024 tokens de saída para o Qwen em CPU. A mudança vale para novas tarefas e preserva os rascunhos e as decisões anteriores. [Ajustar o tamanho das respostas locais](docs/LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team)

## Para quem é o RunVerge

Para equipes de operações que preparam avisos ou procedimentos, equipes de engenharia que revisam trabalhos de IA e desenvolvedores que buscam um ambiente interno com API. Comece por uma tarefa recorrente que alguém da equipe já revise.

## O que fica sob controle

- O colega designado decide sobre um rascunho salvo. Cada novo rascunho tem sua própria designação.
- Um pedido de ajustes guarda os comentários. Uma nova tentativa do modelo exige outra confirmação.
- A tarefa mostra o limite, o gasto confirmado e os valores em conciliação. Quem revisa compara o texto com os materiais de origem.

![Orçamento, gasto confirmado e valores em conciliação](docs/images/pt-BR/execution-controls.svg)

## Como se encaixa com outras ferramentas

LangChain, LangGraph, Deep Agents e DeepSeek Harness oferecem formas de criar ou personalizar agentes. O RunVerge entrega um ambiente de equipe com revisão designada, histórico de tarefas e instalação no Linux.

![Frameworks de agentes e fluxo de equipe do RunVerge](docs/images/pt-BR/starting-points.svg)

## Interfaces para desenvolvimento

[API HTTP](contracts/openapi.json) · [SDK Python](packages/python-sdk) · [SDK TypeScript](packages/typescript-sdk) · [Adaptador MCP](docs/MCP-ADAPTER.md)

Versão preliminar para dados de teste. O fluxo de trabalho em equipe foi verificado no Linux ARM64. Há também um pacote AMD64.

## Licença

O servidor e a interface web usam ELv2. Os SDKs de cliente e os exemplos usam Apache 2.0.
