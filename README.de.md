# RunVerge

**Ein selbst gehosteter Arbeitsbereich für Teams, die Aufgaben an Agenten vergeben und die Ergebnisse gemeinsam prüfen und freigeben.**

Ein Team veröffentlicht einen Agenten für eine wiederkehrende Aufgabe, setzt ein Budget und benennt einen Prüfer. Ausgangsmaterial, Entwurf, Änderungen und die Entscheidung zur geprüften Fassung bleiben zusammen. Entwickler können Agenten und Aufgaben auch über die API anlegen.

[0.14.0-dev.beta1-organization.18](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

## Zu zweit ausprobieren: Einkauf und Prüfung

Für 80 Halterungen stehen zwei Angebote und ein Budget von **1.250 EUR** einschließlich Versand zur Verfügung. Aus den Beispielangeboten lässt sich Folgendes ableiten.

| Anbieter | Was aus dem Angebot hervorgeht | Offene Frage |
| --- | --- | --- |
| Alder | 80 × 15 EUR = 1.200 EUR ohne Versand. | Kostet der Versand höchstens 50 EUR? |
| Birch | 80 × 16 USD = 1.280 USD einschließlich Versand. | Welchen Wechselkurs verwendet der Einkauf? |

Nutzen Sie das Beispiel, fügen Sie die Angebotsbedingungen ein oder importieren Sie UTF-8-Text (TXT, CSV, TSV oder Markdown). Auftrag und beide Angebote teilen sich ein Limit von 16 KiB. Aus PDF oder Excel können Sie die relevanten Zeilen kopieren. Der Agent entwirft den Vergleich. Ein Kollege öffnet die gespeicherte Fassung, prüft die Zahlen anhand der Angebote und gibt sie frei oder bittet um eine Korrektur. Das freigegebene Dokument und der Freigabenachweis stehen zum Download bereit. Der Agent ist für das nächste Angebotspaar wiederverwendbar. [Beispielangebote und Musterlösung](examples/supplier-offers/README.md) · [Ergebnis des Probelaufs](docs/PILOT-RESULTS.md)

Hat ein importierter Text keine passende Fundstelle, sieht der Prüfer den Dateinamen und kann den fehlenden Anbieter in die Preisrechnung aufnehmen.

![Aufgabe, Entwurf, Zuweisung, Prüfung und gespeicherte Entscheidung](docs/images/de/workflow.svg)

## Pilot unter Linux starten

Downloads für Linux — [AMD64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-amd64.tar.gz) · [ARM64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-arm64.tar.gz) · [SHA256SUMS](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/SHA256SUMS)

Laden Sie das AMD64- oder ARM64-Archiv für Ihren Server herunter, prüfen Sie die SHA-256-Prüfsumme und entpacken Sie es. Führen Sie dort diesen Befehl aus. Sie brauchen Docker Engine, Docker Compose und Python 3.

```sh
python3 scripts/pilot_start.py
```

Der Pilot startet Workspace mit Qwen auf der CPU unter einer lokalen Adresse und zeigt die Speicherorte der Zugangsdaten für Einkauf, Prüfung und Verwaltung an. Beim ersten Start werden rund 986 MB Modellgewichte sowie Container-Images geladen. Verwenden Sie für einen entfernten Testserver einen SSH-Tunnel. Für Mitarbeiter gibt es eine Installation mit HTTPS und OIDC.

[Pilot ausprobieren](docs/SUPPLIER-PILOT.md) · [Installation für Organisationen](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Betrieb durch Anbieter](docs/PROVIDER-API.md)

## Was RunVerge mitbringt

Zur Agentenausführung kommen Mitarbeiteranmeldung, Veröffentlichung von Agenten, Aufgabenbudgets, Versionsverlauf und zugewiesene Prüfungen. Ein Agent kann allein arbeiten oder mit einem zweiten Agenten den Entwurf prüfen. Die Freigabe erteilt ein Kollege. Workspace zeigt bestätigte Kosten und noch ungeklärte Anfragen getrennt an.

![Aufgabenbudget, bestätigte Kosten und offene Beträge](docs/images/de/execution-controls.svg)

![Agenten-Frameworks und der Teamablauf in RunVerge](docs/images/de/starting-points.svg)

Würden Sie den Agenten nach dem ersten Vergleich für den nächsten Einkauf einsetzen? Welche Prüfung hat am längsten gedauert? [GitHub Discussions](https://github.com/ArtAndrew/RunVerge/discussions)

## Entwicklerschnittstellen

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [MCP-Adapter](docs/MCP-ADAPTER.md)

Vorabversion für Pilotprojekte mit Testdaten. Server und Workspace verwenden [ELv2](LICENSE), Client-SDKs und Beispiele [Apache 2.0](packages/python-sdk/LICENSE).
