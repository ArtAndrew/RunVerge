# RunVerge

**Un espace de travail auto-hébergé pour les équipes qui confient des tâches à des agents et vérifient les résultats avant de les utiliser.**

Publiez un agent pour une tâche récurrente, fixez un budget et désignez la personne qui relira le brouillon. Chaque tâche conserve les sources, les corrections et la décision sur la version relue. Les développeurs peuvent aussi créer des agents et soumettre des tâches par API.

[0.14.0-dev.beta1-organization.18](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18) · [English](README.md) · [Русский](README.ru.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

## Essayer à deux, avec un acheteur et un collègue

Deux fournisseurs proposent 80 supports pour un budget de **1 250 EUR** livraison comprise. Voici ce que les devis fournis permettent de vérifier.

| Fournisseur | Ce que dit le devis | Question à poser |
| --- | --- | --- |
| Alder | 80 × 15 EUR = 1 200 EUR hors livraison. | La livraison coûtera-t-elle au plus 50 EUR ? |
| Birch | 80 × 16 USD = 1 280 USD livraison comprise. | Quel taux de change applique le service achats ? |

Utilisez l’exemple, collez les conditions ou importez du texte UTF-8 (TXT, CSV, TSV ou Markdown). La demande et les deux offres disposent de 16 Kio au total. Pour un PDF ou un fichier Excel, copiez les lignes utiles. L’agent prépare le comparatif. Envoyez la version enregistrée à un collègue pour qu’il vérifie les chiffres dans les devis, accepte le document ou demande une correction. Téléchargez le document validé et sa preuve d’approbation. Réutilisez l’agent pour les devis suivants. [Devis d’exemple et corrigé](examples/supplier-offers/README.md) · [Résultat de l’essai](docs/PILOT-RESULTS.md)

Si aucune citation ne correspond à un fichier importé, la personne qui vérifie voit son nom et peut ajouter le fournisseur oublié à la feuille de calcul.

![Tâche, brouillon, attribution, relecture et décision enregistrée](docs/images/fr/workflow.svg)

## Lancer le pilote sous Linux

Téléchargements Linux — [AMD64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-amd64.tar.gz) · [ARM64](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/runverge-0.14.0-dev.beta1-organization.18-organization-linux-arm64.tar.gz) · [SHA256SUMS](https://github.com/ArtAndrew/RunVerge/releases/download/0.14.0-dev.beta1-organization.18/SHA256SUMS)

Téléchargez l’archive AMD64 ou ARM64 de votre serveur, vérifiez sa somme SHA-256 et décompressez-la. Exécutez cette commande depuis le répertoire obtenu. Il faut Docker Engine, Docker Compose et Python 3.

```sh
python3 scripts/pilot_start.py
```

Le pilote ouvre Workspace sur une adresse locale avec Qwen sur CPU et indique où se trouvent les fichiers de connexion de l’acheteur, du relecteur et du propriétaire. Le premier lancement télécharge environ 986 Mo de poids et les images de conteneur. Utilisez un tunnel SSH pour un essai à distance. Une installation avec HTTPS et OIDC est prévue pour les employés.

[Essayer le pilote](docs/SUPPLIER-PILOT.md) · [Installer pour une organisation](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) · [Exploitation par un fournisseur](docs/PROVIDER-API.md)

## Ce qu’apporte RunVerge

À l’exécution des agents s’ajoutent la connexion des employés, la publication d’agents, les budgets, l’historique des versions et l’attribution des relectures. Un seul agent ou un binôme rédaction-relecture peut préparer le document. Un collègue prend la décision finale. Workspace distingue les frais confirmés des demandes en attente de rapprochement.

![Budget, dépenses confirmées et montants à rapprocher](docs/images/fr/execution-controls.svg)

![Frameworks d’agents et parcours en équipe dans RunVerge](docs/images/fr/starting-points.svg)

Après cette première comparaison, utiliseriez-vous le même agent pour un autre achat ? Dites-nous quelle vérification a pris le plus de temps. [GitHub Discussions](https://github.com/ArtAndrew/RunVerge/discussions)

## Interfaces de développement

[HTTP API](contracts/openapi.json) · [Python SDK](packages/python-sdk) · [TypeScript SDK](packages/typescript-sdk) · [Adaptateur MCP](docs/MCP-ADAPTER.md)

Version préliminaire pour essais avec des données de test. Serveur et Workspace sous [ELv2](LICENSE). SDK clients et exemples sous [Apache 2.0](packages/python-sdk/LICENSE).
