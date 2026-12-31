<!-- koa-multilingual-v6-20261129:begin -->
> **Référence de développement multilingue :** [Architecture multilingue du dépôt](../MULTILINGUE_ARCHITECTURE.md). Elle décrit le fonctionnement cible achevé et prévaut sur les anciennes orientations linguistiques. Les [adaptations et vérifications du code](../CODE_A_METTRE_A_JOUR_MULTILINGUE.md) sont suivies séparément. Les états de version, preuves historiques, verrous et contrats d’exécution propriétaires restent inchangés.
<!-- koa-multilingual-v6-20261129:end -->

<!-- kOA Doc Server · Docs IA · lot 03 · projet : konfid · proposition dérivée à valider -->
# Navigation IA — konfid

## Utiliser le dépôt actuel

| Tâche | Point d'entrée et vérification |
| --- | --- |
| Vérifier un service déjà démarré | Le [contrat Koali](../../koali.integration.json) attend HTTP 200 sur `GET /live` et `GET /v1/ready`, au port local 8301 par défaut. Le [runbook](../RUNBOOK.md#readiness-failure) explique comment distinguer l'état du processus de celui de ses dépendances. Relever le profil et le port effectifs. |
| Lancer un profil de développement | Suivre le [démarrage du README](../../README.md#quick-start-development) dans un environnement isolé. Son API autonome utilise le port 8080 et expose `/docs` pour explorer OpenAPI. Le jeton local et les scopes de démonstration sont réservés à ce profil. Vérifier la destination avant le bootstrap ou une migration Alembic, qui écrivent en base. |
| Comprendre ou tester une opération | Partir de [l'authentification](../AUTH.md), des [intégrations](../INTEGRATIONS.md) et de [l'implémentation HTTP](../../src/konfid/api.py). Lire le parcours du principal, du tenant et du point d'application de la décision. Pour vérifier la surface HTTP, utiliser le test ciblé ci-dessous. Voir le [Makefile](../../Makefile) pour les contrôles plus larges. |
| Intervenir sur une instance | Utiliser le [runbook](../RUNBOOK.md) et le [guide de production](../PRODUCTION.md). Sélectionner le tenant et la cible avant toute action. Le worker et `konfid process-outbox` peuvent livrer des effets en attente. `konfid export-audit` transmet des données au service d'audit configuré. Ces opérations, les migrations et les rotations nécessitent une autorisation adaptée à leur cible. |

Pour tester l'API sous Windows, ouvrir un terminal PowerShell dédié avec les dépendances de test installées. La [fixture pytest](../../tests/conftest.py) recrée les tables sur l'URL configurée. Affecter explicitement une nouvelle base jetable avant de lancer le test.

```powershell
$konfidTestDb = Join-Path ([IO.Path]::GetTempPath()) ("konfid-test-" + [guid]::NewGuid() + ".db")
$env:KONFID_DATABASE_URL = "sqlite:///" + $konfidTestDb.Replace('\', '/')
$env:PYTHONPATH = 'src'
python -m pytest -q tests/test_api_security.py
```

Consigner la révision, le profil, la commande ou la sonde, le statut et les contrôles effectués. Omettre les jetons et données d'audit privées des traces partagées. Les [résultats de validation](../../VALIDATION.md) sont liés à leur périmètre et à leur date.

## Repères de la capture du 20 novembre 2026

**Objet constaté :** Plan de contrôle de sécurité pour identité, autorisations contextuelles, risque, confinement gouverné et audit.

**Frontière de responsabilité :** L’IdP authentifie, le moteur de politique décide, l’agent au point d’effet applique; Konfid ne devient pas un super-administrateur.

**Source :** `SmartDump_20261120_221507.zip` → `konfid_Code_snapshot.zip` (20 novembre 2026). Le chemin Windows est une déclaration de snapshot, pas une vérification de l'état actuel.

**Statut :** Documentation de navigation dérivée de sources propriétaires, à revoir. Ce document ne vaut ni profil d'ingénierie mesuré, ni certification, ni permission d'exécution.

## Ordre de lecture — fichiers réellement présents dans la capture

1. [`README.md`](../../README.md) — SHA-256 `74fb04acc4889ccb…` dans la capture.
2. [`docs/ARCHITECTURE.md`](../../docs/ARCHITECTURE.md) — SHA-256 `c2215d88725a5bba…` dans la capture.
3. [`docs/INTEGRATIONS.md`](../../docs/INTEGRATIONS.md) — SHA-256 `dd6a45fd215a38f7…` dans la capture.
4. [`docs/BRANCH08_POLICY_BRIDGE.md`](../../docs/BRANCH08_POLICY_BRIDGE.md) — SHA-256 `c1d599a6fa5874a5…` dans la capture.
5. [`SECURITY.md`](../../SECURITY.md) — SHA-256 `a30095ce93ee8d12…` dans la capture.

## Parcours recommandé pour une intervention assistée par IA

1. Identifier la question, le sous-système concerné et les responsabilités du propriétaire.
2. Lire les documents ci-dessus **dans cet ordre**; consulter les contrats et consignes propriétaires plus récents si le checkout a évolué.
3. Tracer le principal, le tenant, l’action et la décision jusqu’au PEP; vérifier les expirations, refus, preuves d’audit et intégrations autorisées.
4. Établir les vérifications effectivement disponibles dans la révision locale, consigner les résultats et ne conclure qu'à l'intérieur du périmètre couvert.
5. Proposer les changements; demander une décision explicite avant toute écriture à effet, déploiement, publication ou promotion de preuves.

## Risque propre à ce dépôt

L’implémentation 0.3.0 est candidate; la configuration de production exige IdP/KMS réels, contrôles réseau et revue de sécurité. Ne jamais tester avec des secrets réels dans un pack.

## Compléments

- [`AI_CONTEXT.md`](AI_CONTEXT.md) : règles de travail et frontières de confiance.
- `AGENTS.md` : s'il existe déjà chez le propriétaire, ses consignes priment sur ces propositions; sinon l'overlay peut en ajouter un sans remplacement.
- `PROFIL_INGENIERIE.md` : optionnel, uniquement après exécution réelle de RepoSurveyor sur un dépôt local et accord explicite pour sa copie.
- Le Framework Kristal v11 est un standard documentaire **facultatif** : lire le profil réellement verrouillé, sans imposer de migration.
