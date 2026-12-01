# RunVerge

**Un espacio de trabajo autogestionado para equipos que encargan tareas a agentes y revisan los resultados.**

[**0.14.0-dev.beta1-organization.15 · Descargas y notas de la versión**](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.15) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

![Tarea, borrador, asignación, revisión y decisión guardada](docs/images/es/workflow.svg)

Entrega al agente una tarea y sus materiales. Cuando guarde un borrador, asígnaselo a un compañero. Lo encontrará en **Asignadas a mí** y podrá aceptarlo o pedir cambios. El borrador y la decisión quedan en el historial.

## Instalación en Linux

Elige el archivo para tu servidor Linux (AMD64 o ARM64), comprueba su SHA-256 y descomprímelo. Necesitarás Docker Compose, Python 3, un certificado HTTPS y un cliente OIDC.

[Instalación e inicio de sesión](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Operaciones del proveedor](docs/PROVIDER-API.md)

## Pruébalo con otra persona

Compara dos ofertas de proveedores. Una persona entrega las condiciones al agente y asigna el borrador a un colega. Este contrasta los precios y los plazos con los originales y acepta el resultado o pide una corrección.

[Pruébalo con otra persona](examples/supplier-offers/README.md)

El administrador de la organización puede elegir un límite de 256 o 1024 tokens de salida para Qwen en CPU. El cambio se aplica a tareas nuevas y conserva los borradores y las decisiones anteriores. [Ajustar la longitud de las respuestas locales](docs/LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team)

## A quién le sirve

A equipos de operaciones que preparan avisos o procedimientos, equipos de ingeniería que revisan trabajo generado con IA y desarrolladores que buscan un espacio interno con API. Empieza con una tarea recurrente que alguien de tu equipo ya revise.

## Qué controla RunVerge

- El revisor asignado decide sobre un borrador guardado. Cada nuevo borrador tiene su propia asignación.
- Una solicitud de cambios conserva los comentarios. Otra ejecución del modelo requiere una confirmación aparte.
- La tarea muestra el límite, los gastos confirmados y los importes pendientes de conciliar. El revisor compara el texto con los materiales de origen.

![Presupuesto, gasto confirmado e importes pendientes](docs/images/es/execution-controls.svg)

## Cómo encaja con otras herramientas

LangChain, LangGraph, Deep Agents y DeepSeek Harness ofrecen formas de construir o personalizar agentes. RunVerge aporta al equipo la interfaz de trabajo, la revisión asignada, el historial y un perfil de instalación en Linux.

![Frameworks de agentes y flujo de equipo de RunVerge](docs/images/es/starting-points.svg)

## Interfaces para desarrollo

[API HTTP](contracts/openapi.json) · [SDK de Python](packages/python-sdk) · [SDK de TypeScript](packages/typescript-sdk) · [Adaptador MCP](docs/MCP-ADAPTER.md)

Versión preliminar para datos de prueba. El flujo de trabajo en equipo se probó en Linux ARM64. También hay un archivo para AMD64.

## Licencia

El servidor y la interfaz web usan ELv2. Los SDK de cliente y los ejemplos usan Apache 2.0.
