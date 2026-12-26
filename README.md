# Succès au cinéma en France → MDBList → Stremio

Ce dépôt maintient une liste MDBList des films ayant réalisé plus d’un million d’entrées en France, à partir des données officielles du CNC. Cette liste peut ensuite être ajoutée comme catalogue dans Stremio.

**La liste conserve tous les films, y compris ceux déjà vus.** Le filtrage éventuel des films vus se règle dans MDBList/Stremio. Le script CNC ne consulte plus l’historique de visionnage.

## Fonctionnement

1. Chaque jour, le programme vérifie si le CNC a publié une nouvelle version de son jeu de données.
2. Si la version a changé, il télécharge le fichier Excel et retrouve les films dans TMDb.
3. Il synchronise la liste MDBList avec le catalogue CNC complet : ajout des films manquants et retrait des films qui ne figurent plus dans la source.
4. Sans nouvelle version CNC, aucune lecture ou modification de la liste MDBList n’est effectuée.

La première exécution après le changement de fonctionnement effectue une remise à niveau unique pour réintégrer les films précédemment retirés parce qu’ils étaient vus. Elle réutilise le catalogue enregistré si le CNC n’a pas changé.

La synchronisation Halloween et la gestion des listes thématiques supplémentaires ont été supprimées. L’ancienne variable `MDBLIST_ADDITIONAL_LISTS` et l’ancien secret `MDBLIST_WATCHED_LIST_ID` ne sont plus utilisés et peuvent être supprimés des paramètres GitHub.

## Configuration sur GitHub

Crée une liste **statique** dans MDBList, puis renseigne les secrets suivants dans **Settings → Secrets and variables → Actions** :

| Secret | Utilisation |
| --- | --- |
| `TMDB_API_TOKEN` | Jeton de lecture TMDb ou clé API v3 pour identifier les films. |
| `MDBLIST_API_KEY` | Clé API de ton compte MDBList. |
| `MDBLIST_OUTPUT_LIST_ID` | ID numérique ou chemin `utilisateur/nom-de-liste` de la liste statique à maintenir. |
| `SMTP_USERNAME` | Compte Gmail utilisé pour les notifications. |
| `SMTP_PASSWORD` | Mot de passe d’application Gmail. |

Les clés sont disponibles dans les paramètres [TMDb](https://www.themoviedb.org/settings/api) et [MDBList](https://mdblist.com/preferences/). Une URL de preset comme `movies/?preset=7095` ne peut pas servir de liste de sortie.

Le workflow [weekly-sync.yml](.github/workflows/weekly-sync.yml) vérifie le CNC chaque jour à **07:17 UTC**, soit 08:17 en hiver et 09:17 en été à Paris. Il peut aussi être lancé depuis **Actions → Sync CNC million-entry films to MDBList → Run workflow**. Coche `dry_run` pour simuler une mise à jour sans modifier MDBList ni enregistrer le nouvel état. Un lancement manuel conserve la vérification de version : il ne force pas une reconstruction si le CNC n’a pas changé et que la remise à niveau initiale est déjà terminée.

Après une synchronisation réussie, le workflow enregistre automatiquement la date traitée et le catalogue résolu dans le dépôt. Lorsqu’une nouvelle version CNC a été traitée, il envoie un email de confirmation à l’adresse définie dans le workflow.

## Ajouter le catalogue dans Stremio

Ouvre la liste de sortie dans MDBList et utilise l’intégration **Stremio Lists / Add to Stremio**. Le catalogue est ensuite rafraîchi par cette intégration.

Le script n’utilise aucun identifiant Stremio. Ce dépôt gère les listes de films ; il ne fournit pas de vidéos ni de sources de lecture.

## Films non reconnus ou ambigus

Si un film ne peut pas être identifié avec certitude dans TMDb, le programme s’arrête **avant toute modification de MDBList**.

1. Télécharge l’artefact `cnc-sync-report` depuis l’exécution GitHub Actions.
2. Consulte `unresolved.json` pour trouver les films concernés et les candidats proposés.
3. Complète [overrides.json](overrides.json) avec la clé du film et l’identifiant TMDb retenu.
4. Enregistre la correction dans le dépôt et relance le workflow.

Exemple de correspondance manuelle :

```json
{
  "titre normalise|2024": 123456
}
```

Lors d’une nouvelle version CNC, les films à résoudre sont également envoyés par email. Une ambiguïté bloque toute la mise à jour : aucun catalogue partiel n’est appliqué.

## Utilisation locale

```bash
git clone https://github.com/RomSom75/Stremio.git
cd Stremio
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Crée un fichier `.env` à la racine du dépôt :

```dotenv
TMDB_API_TOKEN=ton_jeton_tmdb
MDBLIST_API_KEY=ta_cle_mdblist
MDBLIST_OUTPUT_LIST_ID=utilisateur/nom-de-liste
CNC_DATASET_URL=https://www.data.gouv.fr/api/1/datasets/r/8e92a471-00a9-445c-ad41-56fe484605b0
```

| Commande | Effet |
| --- | --- |
| `python sync.py --check-update` | Vérifie si une synchronisation est nécessaire, sans contacter MDBList. |
| `python sync.py --dry-run` | Calcule les changements si une synchronisation est nécessaire, sans les appliquer. |
| `python sync.py` | Met à jour la liste si une synchronisation est nécessaire. |
| `python sync.py --force --dry-run` | Force la reconstruction du catalogue et simule les changements. |
| `python sync.py --force` | Force la reconstruction et la synchronisation, même sans nouvelle version CNC. |

Les rapports sont enregistrés dans `reports/`. Le fichier `cnc-catalog.json` contient les identifiants TMDb résolus ; `cnc-state.json` conserve la date CNC traitée et le marqueur `include_watched` de la remise à niveau initiale. Le mode simulation ne modifie pas ces deux fichiers.

Les fichiers `.env`, l’environnement local et les rapports sont exclus de Git par `.gitignore`.

## Sauvegarde des visionnages MDBList → Trakt

MDBList est désormais la source. Le workflow [trakt-mdblist.yml](.github/workflows/trakt-mdblist.yml) sauvegarde les films et épisodes vus dans Trakt avec la date du dernier visionnage de chaque élément. Les rapprochements utilisent l'identifiant TMDb du film ou de l'épisode lui-même, jamais le numéro de saison/épisode ni l'identifiant de la série.

- Aucun visionnage n'est effacé ou écrit dans MDBList.
- Un élément absent de Trakt ou vu plus récemment dans MDBList est ajouté à Trakt avec sa date de visionnage ; les éléments déjà alignés et les dates Trakt plus récentes restent inchangés.
- Les notes, listes, statuts non vus et anciennes répétitions de visionnage ne sont pas synchronisés.
- Les éléments non reconnus par Trakt sont signalés par des compteurs ; les logs publics ne contiennent pas l'historique détaillé.

### Autorisation unique

Réutilise les secrets Actions `TRAKT_USERNAME`, `TRAKT_CLIENT_ID` et `MDBLIST_API_KEY` existants. Pour écrire dans Trakt, une autorisation OAuth est aussi nécessaire.

1. Crée un [jeton GitHub fine-grained](https://github.com/settings/personal-access-tokens/new), limité **au seul dépôt RomSom75/Stremio**, avec la permission de dépôt **Secrets: Read and write**. Enregistre-le comme secret d'Actions `TRAKT_GITHUB_SECRETS_TOKEN`. Il servira à conserver le nouveau jeton OAuth Trakt après chaque renouvellement. Le script crée également le secret technique `TRAKT_SECRETS_WRITE_PROBE` pour vérifier l'accès en écriture avant de consommer le jeton OAuth à usage unique.
2. Sur ton Mac, installe GitHub CLI (`brew install gh`) si nécessaire, puis connecte-toi avec `gh auth login`. Depuis le dépôt mis à jour, lance `python3 authorize_trakt.py` et autorise ton application Trakt personnelle avec le code affiché dans le terminal. Le script enregistre le jeton de renouvellement dans le secret `TRAKT_REFRESH_TOKEN` sans l'imprimer. Ne lance jamais ce script dans les logs publics de GitHub Actions.
3. Dans **Actions → MDBList vers Trakt → Run workflow**, exécute d'abord la simulation (la case `apply` reste décochée). Elle ne modifie aucun historique, mais renouvelle et enregistre le jeton OAuth.
4. Si les compteurs te conviennent, lance avec `apply` coché. Une relecture de Trakt vérifie les ajouts.
5. Pour activer l'exécution quotidienne à **03:23, heure de Paris**, crée la variable Actions `TRAKT_BACKUP_ENABLED=true`. L'ancienne variable `TRAKT_SYNC_ENABLED` est désormais ignorée : le flux Trakt vers MDBList ne s'exécute plus.

Le jeton de renouvellement Trakt est à usage unique ; il est renouvelé et enregistré immédiatement à chaque exécution. Si l'autorisation expire ou si le jeton GitHub est révoqué, renouvelle les accès avant de relancer. En cas d'échec, un mail est envoyé comme auparavant.

Le workflow manuel [recuperer-cle.yml](.github/workflows/recuperer-cle.yml) permet également d’envoyer la clé MDBList par email à l’adresse définie dans ce fichier.

## Tests

```bash
python -m unittest discover -s tests_cnc -v
python -m unittest discover -s tests_trakt_mdblist -v
```

## Sources

- [Jeu de données officiel du CNC sur data.gouv.fr](https://www.data.gouv.fr/datasets/films-ayant-realise-plus-dun-million-dentrees)
- [Recherche de films TMDb](https://developer.themoviedb.org/reference/search-movie)
- [API MDBList](https://api.mdblist.com/docs/)
- [Intégrations MDBList](https://mdblist.com/apps/)

## Catalogue cumulatif LoveMarcel

Le workflow `LoveMarcel vers MDBList` alimente la liste statique
`romain85/lovemarcel` avec les films, courts métrages, documentaires et séries
identifiés dans le catalogue public LoveMarcel. Il réutilise `TMDB_API_TOKEN`
et `MDBLIST_API_KEY`. Aucune clé supplémentaire n'est nécessaire.

- **Ajouts uniquement** : aucun titre n'est supprimé, même s'il disparaît de
  LoveMarcel ou s'il est déjà vu. L'historique de visionnage n'est pas consulté.
- Les films et séries utilisent des identifiants séparés ; les doublons sont ignorés.
- Les regroupements éditoriaux ne sont pas identifiés comme des œuvres.
- Une identification automatique exige un titre exact (français ou original)
  et la même année. Les ambiguïtés sont conservées dans le rapport, sans bloquer
  les autres ajouts. Les compilations sans année nécessitent une correction.
- L'historique `lovemarcel-catalog.json` est cumulatif et enregistré même après
  une erreur d'écriture MDBList. Une relance tente à nouveau les ajouts manquants.

Dans **Actions → LoveMarcel vers MDBList → Run workflow**, le lancement est une
**simulation par défaut**. Cocher `apply` applique les ajouts. L'exécution
quotidienne est prévue à **05:41 UTC** (06:41 en hiver, 07:41 en été à Paris)
et s'active avec la variable Actions `LOVEMARCEL_SYNC_ENABLED=true`.

L'artefact `lovemarcel-sync-report` contient le catalogue extrait (`source.json`),
les titres non résolus et leurs candidats (`unresolved.json`), le catalogue
proposé et les ajouts calculés (`changes.json`). La simulation ne modifie ni
MDBList ni l'historique du dépôt. Après application, une relecture de MDBList
confirme la présence des titres ajoutés ; une absence provoque une erreur.

Pour corriger une correspondance, renseigner dans `lovemarcel-overrides.json`
l'identifiant LoveMarcel (clé `source_id` du rapport) et l'identifiant TMDb :

```json
{
  "12345": 67890
}
```

Le type film/série reste celui de la source. Vérifier l'identifiant avant de
l'enregistrer : une correction ne supprime jamais une ancienne correspondance
qui aurait déjà été ajoutée à MDBList.

```bash
python sync_lovemarcel.py --catalogue-only  # catalogue public, sans clés
python sync_lovemarcel.py                   # simulation avec les deux clés
python sync_lovemarcel.py --apply           # appliquer les ajouts
python -m unittest discover -s tests_lovemarcel -v
```

Les formats de requête sont décrits dans les documentations officielles
[TMDb films](https://developer.themoviedb.org/reference/search-movie),
[TMDb séries](https://developer.themoviedb.org/reference/search-tv) et
[MDBList](https://api.mdblist.com/docs/). La pagination MDBList utilise
`offset`, toujours pris en charge ; chaque type est lu séparément par pages
pour éviter de tronquer les listes mixtes.
