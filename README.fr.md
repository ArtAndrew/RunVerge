# RunVerge

**Un espace de travail auto-hébergé pour confier des tâches à des agents et faire vérifier leurs résultats en équipe.**

[**0.14.0-dev.beta1-organization.15 · Téléchargements et notes de version**](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.15) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

![Tâche, brouillon, attribution, relecture et décision enregistrée](docs/images/fr/workflow.svg)

Donnez à l’agent une tâche et ses sources. Confiez ensuite le brouillon enregistré à un collègue. Il le retrouve dans **Mes relectures**, puis l’accepte ou demande des corrections. Le brouillon et la décision restent dans l’historique.

## Installation sous Linux

Téléchargez l’archive de votre serveur Linux (AMD64 ou ARM64), vérifiez sa somme SHA-256 et décompressez-la. Prévoyez Docker Compose, Python 3, un certificat HTTPS et un client OIDC.

[Installer et se connecter](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Exploitation par un fournisseur](docs/PROVIDER-API.md)

## Essayer à deux

Comparez deux offres de fournisseurs. Une personne transmet les conditions à l’agent et confie le brouillon à un collègue. Celui-ci vérifie les prix et les délais dans les offres originales, puis accepte le résultat ou demande une correction.

[Essayer à deux](examples/supplier-offers/README.md)

Le propriétaire de l’organisation peut limiter les réponses du modèle Qwen sur CPU à 256 ou 1024 jetons. Le réglage s’applique aux nouvelles tâches. Les anciens brouillons et les décisions sont conservés. [Régler la longueur des réponses du modèle local](docs/LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team)

## À qui s’adresse RunVerge ?

Aux équipes qui rédigent des annonces ou des procédures, aux équipes techniques qui relisent des résultats d’IA et aux développeurs qui veulent un espace interne avec une API. Commencez par une tâche récurrente que votre équipe vérifie déjà.

## Ce que RunVerge conserve

- Le relecteur désigné décide sur un brouillon enregistré. Chaque nouveau brouillon a sa propre attribution.
- La demande de correction conserve les remarques. Un nouvel essai du modèle demande une confirmation distincte.
- Le plafond, les dépenses confirmées et les montants à rapprocher sont visibles séparément. Le relecteur compare le texte à ses sources.

![Budget, dépenses confirmées et montants à rapprocher](docs/images/fr/execution-controls.svg)

## Comment RunVerge s’intègre à vos outils

LangChain, LangGraph, Deep Agents et DeepSeek Harness donnent des moyens de construire ou de personnaliser des agents. RunVerge fournit l’espace de travail, la relecture attribuée, l’historique et l’installation Linux pour l’équipe.

![Frameworks d’agents et parcours en équipe dans RunVerge](docs/images/fr/starting-points.svg)

## Interfaces de développement

[API HTTP](contracts/openapi.json) · [SDK Python](packages/python-sdk) · [SDK TypeScript](packages/typescript-sdk) · [Adaptateur MCP](docs/MCP-ADAPTER.md)

Version de développement destinée aux données de test. Le parcours en équipe a été vérifié sous Linux ARM64. Une archive AMD64 est également disponible.

## Licence

Le serveur et l’interface web utilisent ELv2. Les SDK clients et les exemples utilisent Apache 2.0.
