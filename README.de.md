# RunVerge

**Ein selbst gehosteter Arbeitsbereich für Teams, die Agenten beauftragen und deren Ergebnisse prüfen.**

[**0.14.0-dev.beta1-organization.15 · Downloads und Versionshinweise**](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.15) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

![Aufgabe, Entwurf, Zuweisung, Prüfung und gespeicherte Entscheidung](docs/images/de/workflow.svg)

Geben Sie dem Agenten eine Aufgabe und die Ausgangsmaterialien. Weisen Sie den gespeicherten Entwurf einem Kollegen zu. Unter **Mir zugewiesen** kann er ihn annehmen oder Änderungen anfordern. Entwurf und Entscheidung bleiben im Aufgabenverlauf.

## Installation unter Linux

Laden Sie das Archiv für Ihren Linux-Server (AMD64 oder ARM64) herunter, prüfen Sie die SHA-256-Prüfsumme und entpacken Sie es. Für die Installation brauchen Sie Docker Compose, Python 3, ein HTTPS-Zertifikat und einen OIDC-Client.

[Installation und erste Anmeldung](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Betrieb durch einen Anbieter](docs/PROVIDER-API.md)

## Mit einem Kollegen ausprobieren

Vergleichen Sie zwei Lieferantenangebote. Eine Person gibt dem Agenten die Konditionen und weist den Entwurf einem Kollegen zur Prüfung zu. Dieser gleicht Preise und Lieferfristen mit den Originalen ab und nimmt den Entwurf an oder bittet um eine Korrektur.

[Mit einem Kollegen ausprobieren](examples/supplier-offers/README.md)

Der Inhaber der Organisation kann die Ausgabe des lokalen Qwen-Modells auf der CPU auf 256 oder 1024 Token begrenzen. Die Einstellung gilt für neue Aufgaben. Frühere Entwürfe und Entscheidungen bleiben erhalten. [Antwortlänge des lokalen Modells einstellen](docs/LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team)

## Für wen eignet sich RunVerge?

Für Teams, die Ankündigungen oder Anleitungen erstellen, für Entwicklungsteams, die KI-Ergebnisse prüfen, und für Entwickler, die einen internen Arbeitsbereich mit API brauchen. Beginnen Sie mit einer wiederkehrenden Aufgabe, die Ihr Team bereits prüft.

## Was RunVerge festhält

- Der zugewiesene Prüfer entscheidet über einen gespeicherten Entwurf. Ein neuer Entwurf kann erneut zugewiesen werden.
- Änderungswünsche bleiben erhalten. Ein neuer Modelllauf erfordert eine separate Bestätigung.
- Das Aufgabenlimit, bestätigte Kosten und offene Beträge sind getrennt sichtbar. Prüfer gleichen den Entwurf mit den Quellen ab.

![Aufgabenbudget, bestätigte Kosten und offene Beträge](docs/images/de/execution-controls.svg)

## Wie es sich in die Werkzeuglandschaft einfügt

LangChain, LangGraph, Deep Agents und DeepSeek Harness bieten Möglichkeiten, Agenten zu bauen und anzupassen. RunVerge bringt den Arbeitsbereich, die Prüfzuweisung, den Verlauf und die Linux-Installation für das Team mit.

![Agenten-Frameworks und der Teamablauf in RunVerge](docs/images/de/starting-points.svg)

## Schnittstellen für Entwickler

[HTTP-API](contracts/openapi.json) · [Python-SDK](packages/python-sdk) · [TypeScript-SDK](packages/typescript-sdk) · [MCP-Adapter](docs/MCP-ADAPTER.md)

Entwicklungsversion für Testdaten. Der Teamablauf wurde unter Linux ARM64 geprüft. Ein Archiv für AMD64 steht ebenfalls bereit.

## Lizenz

Server und Weboberfläche verwenden ELv2. Client-SDKs und Beispiele verwenden Apache 2.0.
