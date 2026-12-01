# RunVerge

**Un espacio de trabajo autoalojado para equipos que encargan tareas a agentes y revisan el resultado antes de usarlo.**

Publica un agente para una tarea recurrente, fija un presupuesto y elige quién revisará el borrador. Cada tarea conserva el material original, las correcciones y la decisión sobre la versión revisada. Los desarrolladores también pueden crear agentes y enviar tareas por API.

[0.14.0-dev.beta1-organization.18](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

## Pruébalo con un comprador y un revisor

Hay dos ofertas por 80 soportes y un presupuesto de **1.250 EUR** con transporte incluido. Esto es lo que se puede comprobar en los documentos de ejemplo.

| Proveedor | Qué dice la oferta | Qué falta por aclarar |
| --- | --- | --- |
| Alder | 80 × 15 EUR = 1.200 EUR antes del transporte. | ¿Costará el envío 50 EUR o menos? |
| Birch | 80 × 16 USD = 1.280 USD con transporte. | ¿Qué tipo de cambio aplica el departamento de compras? |

Usa el ejemplo, pega las condiciones o importa texto UTF-8 (TXT, CSV, TSV o Markdown). El encargo y las dos ofertas comparten un límite de 16 KiB. Si tienes un PDF o un Excel, copia las filas pertinentes. El agente prepara la comparación. Envía la versión guardada a un colega para que contraste las cifras con las ofertas, la acepte o pida un cambio. Descarga el documento aceptado y su registro de aprobación. El agente queda listo para las siguientes ofertas. [Ofertas de ejemplo y solución](examples/supplier-offers/README.md) · [Resultado de la prueba](docs/PILOT-RESULTS.md)

Si ninguna cita coincide con un archivo importado, quien revisa ve su nombre y puede añadir al proveedor omitido a la hoja de cálculo.

![Tarea, borrador, asignación, revisión y decisión guardada](docs/images/es/workflow.svg)

## Instalar el piloto en Linux

Descargas para Linux — [AMD64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-amd64.tar.gz) · [ARM64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-arm64.tar.gz) · [SHA256SUMS](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/SHA256SUMS)

Descarga el archivo AMD64 o ARM64 de tu servidor, comprueba su SHA-256 y descomprímelo. Ejecuta este comando desde esa carpeta. Necesitas Docker Engine, Docker Compose y Python 3.

```sh
python3 scripts/pilot_start.py
```

El piloto abre Workspace en la dirección local con Qwen en CPU e indica dónde encontrar los archivos de acceso del comprador, el revisor y el propietario. La primera ejecución descarga unos 986 MB de pesos y las imágenes de contenedor. Para un servidor remoto usa un túnel SSH. Para empleados hay una instalación con HTTPS y OIDC.

[Probar el piloto](docs/SUPPLIER-PILOT.md) · [Instalar para una organización](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Operaciones del proveedor](docs/PROVIDER-API.md)

## Qué aporta RunVerge

Además de ejecutar agentes, incluye acceso de empleados, publicación de agentes, presupuestos, historial de versiones y asignación de revisiones. Puede trabajar un solo agente o una pareja que redacte y revise. Un colega toma la decisión final. Workspace separa los gastos confirmados de las solicitudes pendientes de conciliación.

![Presupuesto, gasto confirmado e importes pendientes](docs/images/es/execution-controls.svg)

![Frameworks de agentes y flujo de equipo de RunVerge](docs/images/es/starting-points.svg)

Después de comparar dos ofertas, ¿usarías el agente para la siguiente compra? Cuéntanos qué comprobación te llevó más tiempo. [GitHub Discussions](https://github.com/ArtAndrew/RunVerge/discussions)

## Interfaces de desarrollo

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [Adaptador MCP](docs/MCP-ADAPTER.md)

Versión preliminar para pilotos con datos de prueba. Servidor y Workspace bajo [ELv2](LICENSE). SDK de cliente y ejemplos bajo [Apache 2.0](packages/python-sdk/LICENSE).
