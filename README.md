# automate_travel_blogger en Python

Reproduction modulaire du scénario Make `automate_travel_blogger`. Le pipeline lit
une ligne de l'onglet `Articles`, génère un article anglais avec Gemini, cherche
une photo Unsplash, crée un document Google Docs, publie l'article sur Blogger
en mode `LIVE` par défaut, puis écrit son URL publique dans Google Sheets. Le
statut peut être basculé en `DRAFT` via la configuration.

## Architecture

| Fichier | Module Make | Fonction |
|---|---|---|
| `modules/01_filter_sheets_rows.py` | Google Sheets `filterRows` (1) | Sélectionne une ligne A:H où F est vide, D rempli et H différent de `oui`. |
| `modules/02_generate_article_gemini.py` | Gemini `createACompletionGeminiPro` (2) | Génère un article anglais d'au moins 1 000 mots en HTML. |
| `modules/03_get_unsplash_photo.py` | Unsplash `getRandomPhoto` (4) | Cherche une photo de paysage et ses crédits. |
| `modules/04_create_google_doc.py` | Google Docs `createADocument` (9) | Crée un document dans le dossier Drive cible. |
| `modules/05_create_blogger_draft.py` | Blogger `ActionCreatePost` (5) | Crée un post `LIVE` par défaut ou `DRAFT` selon la configuration. |
| `modules/06_get_blogger_post.py` | HTTP `MakeRequest` (8) | Adaptateur du pipeline vers le client HTTP Blogger autonome et son `.env` dédié. |
| `modules/http_blogger_published_url.py` | Client HTTP autonome | GET OAuth2 Blogger v3; retourne `publishedURL`, `status` et la réponse brute. |
| `modules/07_update_sheets_row.py` | Google Sheets `updateRow` (6) | Écrit le statut en F et une URL publique en G uniquement si elle est fournie. |
| `main.py` | Orchestrateur | Enchaîne les étapes, journalise la progression et gère les erreurs. |

`modules/common.py` centralise OAuth Google et la validation des paramètres. Les
fichiers Python comportent des commentaires explicatifs en français au fil des
instructions. Les tests simulés ne créent aucune ressource distante.

## Prérequis et configuration

- Python 3.10 ou plus récent.
- Un projet Google Cloud avec les API Google Sheets, Drive, Docs et Blogger activées.
- Une clé Gemini et une clé Unsplash.
- Un compte Google autorisé à accéder au tableur, au dossier Drive et au blog Traveling.

Copiez `.env.example` vers `.env` ou vers un fichier `.env.<profil>`, puis
complétez les valeurs nécessaires :

| Variable | Où l'obtenir / usage |
|---|---|
| `GEMINI_API_KEY` | Google AI Studio; génération de texte Gemini. |
| `UNSPLASH_ACCESS_KEY` | Unsplash Developers, application enregistrée; recherche photo. |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | Google Cloud Console → Identifiants → ID client OAuth de type application de bureau, destiné au script Python. |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | Facultatif : chemin local du JSON du compte de service, utile pour Sheets/Drive. Partagez le tableur et le dossier avec l'adresse e-mail de ce compte. Blogger nécessite un OAuth utilisateur ayant accès au blog. |
| `GOOGLE_SHEETS_ID` / `GOOGLE_SHEET_NAME` | ID du tableur et nom de l'onglet source du profil. |
| `GOOGLE_DRIVE_FOLDER_ID` | ID du dossier Drive cible. |
| `BLOGGER_BLOG_ID` | Identifiant du blog ciblé par le profil. |
| `BLOGGER_POST_STATUS` | `LIVE` (par défaut) publie l'article immédiatement; utiliser `DRAFT` pour le garder privé. |
| `BLOGGER_HTTP_TIMEOUT` / `BLOGGER_HTTP_RETRIES` | Délai maximal en secondes (40 par défaut) et nombre de reprises (2 par défaut) pour le GET Blogger. |
| `PUBLISH_INTERVAL_MINUTES` | Intervalle entre les lancements de l'automatisation par `scheduler.py` (60 minutes par défaut; valeur minimale : 1). |
| `GOOGLE_TOKEN_FILE` | Chemin du jeton OAuth utilisateur sauvegardé après le premier consentement. |

### Ajouter un profil de blog

Pour ajouter un blog sans modifier le dépôt, copiez `.env.example` vers
`.env.<nom_blog>` (par exemple `.env.automaintenance`) et renseignez au minimum
`GOOGLE_SHEETS_ID`, `GOOGLE_SHEET_NAME` et `BLOGGER_BLOG_ID`, ainsi que les
clés API et identifiants requis. Le profil HTTP Blogger peut réutiliser les
valeurs de `modules/.env.http_blogger` lorsque ses paramètres ne sont pas
présents dans le fichier de profil. Les fichiers `.env` et `.env.*` sont ignorés
par Git.

Lancez le pipeline avec le profil choisi :

```bash
./setup.sh run <nom_blog>
# Exemple
./setup.sh run automaintenance
```

Le profil doit correspondre à un fichier `.env.<profil>` existant; sinon le
script s'arrête avec un message explicite. Sans profil, `.env` est chargé.
L'exécution directe accepte également `python main.py --profile <nom_blog>`;
la variable `BLOG_PROFILE=<nom_blog>` est aussi prise en charge.

La génération d'article utilise `gemini-3.5-flash-lite` en premier. En cas de
HTTP 429/503 ou d'un quota signalé en HTTP 403, elle essaie dans l'ordre
`gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.6-flash`,
`gemini-3.5-flash-lite`, puis `gemini-3.1-flash-lite` (sans répéter le modèle
principal). Les erreurs temporaires HTTP 500/502/504 conservent leurs reprises
avec délai croissant.

Activez les API correspondantes dans Google Cloud et configurez l'écran de
consentement OAuth. Les identifiants « Application Web » et URL de rappel du PDF
servent à la connexion HTTP dans Make; le script Python utilise un client OAuth
« Application de bureau » distinct. Les deux clients nécessitent les scopes
utilisés par leurs propres appels : Blogger pour HTTP dans Make; Sheets, Drive,
Docs et Blogger pour le script Python. Le callback Python utilise une adresse
loopback `127.0.0.1` sur un port local libre; aucune URL Make n'est à ajouter au
client Desktop. Au premier appel réel, une fenêtre de navigateur demande
l'autorisation; le jeton est enregistré dans `token.json`. Ne partagez pas `.env`,
`token.json` ou le fichier JSON de compte de service. L'authentification OAuth
utilisateur est requise pour Blogger; un compte de service seul ne suffit pas.

## Installation

Sous Linux/macOS, le script installe un environnement `.venv` et les dépendances :

```bash
chmod +x setup.sh
./setup.sh
```

Le script `setup.sh` utilise `python3` par défaut. Pour préciser l'interpréteur,
définissez `PYTHON`, par exemple `PYTHON=python ./setup.sh`.

Sous Windows, le script shell peut être lancé via Git Bash/WSL. Sinon, installez
les dépendances dans un environnement virtuel avec :

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## Exécution complète

Après avoir renseigné `.env` et les accès Google :

```bash
./setup.sh run
# ou, après installation :
python main.py
```

Une interface graphique permet aussi de configurer les services et de lancer le
scénario sans passer par le terminal :

```powershell
py gui_app.py
```

Le tableau de bord propose un mode Mock sans appel API ni création de ressource
distante. Les formulaires enregistrent leurs valeurs dans `.env`; les clés
secrètes y sont masquées dans l’interface.
Dans l’onglet « Exécution », l’intervalle `PUBLISH_INTERVAL_MINUTES` est éditable
et enregistré dans `.env` au démarrage de l’automatisation. Le bouton de
planification lance/arrête `scheduler.py`; « Publier maintenant » exécute
`main.py --json` une fois. Le mode Mock ne concerne que cette exécution manuelle.
Les sorties sont affichées en direct et la fermeture de l’interface demande un
arrêt propre au planificateur. `python-dotenv` est installé via
`pip install -r requirements.txt`.

Pour afficher le résultat structuré :

```bash
python main.py --json
# ou pour un profil précis
python main.py --profile automaintenance --json
```

Le scénario s'arrête explicitement à la première erreur API. Si aucune ligne ne
correspond aux filtres, il se termine normalement sans créer d'article.
Attention : une exécution réelle avec `BLOGGER_POST_STATUS=LIVE` rend l'article
public immédiatement. Pour tester sans publier, utilisez `--mock` ou définissez
`BLOGGER_POST_STATUS=DRAFT` dans `.env`.

## Planification automatique

Le planificateur charge `.env` (ou `.env.<profil>` avec `--profile`) sans
écraser les variables déjà présentes dans l'environnement et lance le pipeline
tout de suite, puis à l'intervalle défini par `PUBLISH_INTERVAL_MINUTES`
(60 minutes par défaut). Si une exécution dépasse un intervalle, les occurrences
manquées sont ignorées; aucun second processus n'est lancé en parallèle.
`SIGINT`, `SIGTERM` et `Ctrl+C` arrêtent proprement le planificateur et son
processus enfant.

En développement :

```bash
python scheduler.py
python scheduler.py --profile automaintenance
```

En production avec `nohup` :

```bash
nohup python scheduler.py >> scheduler.log 2>&1 &
```

Pour un service `systemd`, configurez au minimum `WorkingDirectory`,
`ExecStart=/chemin/vers/venv/bin/python /chemin/vers/projet/scheduler.py` et
`Restart=on-failure`; fournissez les variables d'environnement nécessaires via
un fichier protégé ou l'environnement du service.

## Publication périodique avec GitHub Actions

Le workflow `.github/workflows/travel-publisher.yml` publie `travel` et
`automaintenance` toutes les 15 minutes sur un runner Linux. Il crée le fichier
`.env.<profil>` à partir des secrets, puis lance `./setup.sh run <profil>`.
Dans l’onglet Actions, `workflow_dispatch` permet de choisir `all`, `travel` ou
`automaintenance`.

Ajoutez ces **Actions repository secrets** communs dans les paramètres GitHub :

| Secret | Contenu |
|---|---|
| `GEMINI_API_KEY` | Clé API Gemini. |
| `UNSPLASH_ACCESS_KEY` | Clé API Unsplash. |
| `GOOGLE_TOKEN_JSON_BASE64` | Contenu de `token.json` encodé en base64; le jeton doit avoir un refresh token valide et les scopes Google requis. |
| `HTTP_BLOGGER_ENV_BASE64` | Fichier complet `modules/.env.http_blogger` encodé en base64, avec les identifiants OAuth Blogger et un refresh/access token valide. |
| `GOOGLE_SERVICE_ACCOUNT_JSON_BASE64` | Facultatif : fichier JSON du compte de service encodé en base64 pour Sheets/Drive. Blogger utilise toujours le jeton OAuth utilisateur. |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | Facultatifs si les identifiants OAuth sont déjà inclus dans `token.json`; utiles pour renouveler ou réautoriser le jeton. |

Ajoutez également les secrets propres à chaque blog. Les variables de dépôt
utilisées auparavant pour `travel` doivent être migrées vers les secrets
préfixés `TRAVEL_` :

| Secrets `travel` | Secrets `automaintenance` |
|---|---|
| `TRAVEL_SHEET_ID` | `AUTOMAINTENANCE_SHEET_ID` |
| `TRAVEL_SHEET_NAME` | `AUTOMAINTENANCE_SHEET_NAME` |
| `TRAVEL_DRIVE_FOLDER_ID` | `AUTOMAINTENANCE_DRIVE_FOLDER_ID` |
| `TRAVEL_BLOG_ID` | `AUTOMAINTENANCE_BLOG_ID` |

`TRAVEL_BLOGGER_POST_STATUS` et `AUTOMAINTENANCE_BLOGGER_POST_STATUS` sont
facultatifs; leur valeur par défaut est `LIVE`. Utilisez `DRAFT` pour éviter
une publication publique immédiate.

Sous Linux, encodez les fichiers sensibles sans les ajouter au dépôt :

```bash
base64 -w 0 token.json
base64 -w 0 modules/.env.http_blogger
```

Le workflow reconstruit `token.json`, `modules/.env.http_blogger` et le fichier
de profil sur le runner à partir des secrets; il ne journalise pas leur
contenu. `GOOGLE_SERVICE_ACCOUNT_JSON_BASE64` reste facultatif et, s'il est
fourni, recrée `service-account.json`.

## Tester les modules séparément

Les tests simulés ne nécessitent ni clés valides ni accès réseau :

```bash
./setup.sh test-module 1
./setup.sh test-module gemini
python main.py --module 03_get_unsplash_photo --mock
python main.py --module update_sheets_row --mock --json
```

Numéros de séquence (avec ou sans zéro initial) et alias acceptés : `1`/`filter`, `2`/`gemini`, `3`/`unsplash`,
`4`/`google_doc`, `5`/`blogger_draft`, `6`/`blogger_post`, `7`/`update_sheets`.
Pour exercer une étape réelle indépendamment, appelez `python main.py --module N`
sans `--mock`; les données d'exemple conviennent aux étapes 2 à 7, tandis que le
module 1 lit le tableur configuré. Le mode réel nécessite les autorisations et
les clés appropriées et peut créer des documents ou brouillons.
Le module 6 peut être testé sans accès réseau avec
`python main.py --module blogger_post --mock --json`.

## Client HTTP Blogger autonome

Le module `modules/http_blogger_published_url.py` lit uniquement
`modules/.env.http_blogger` (ou le chemin passé avec `--env-path`), sans charger
ni modifier l'environnement du pipeline. Copiez
`modules/.env.http_blogger.example` vers ce fichier dédié et renseignez les
paramètres OAuth et l'ID du blog. Le fichier réel est ignoré par Git.
`HTTP_BLOGGER_CLIENT_ID` et `HTTP_BLOGGER_CLIENT_SECRET` identifient l'application,
mais ne sont pas eux-mêmes des jetons d'accès : Make masque la connexion OAuth
derrière son écran de consentement et conserve les jetons pour ses requêtes.
Un script Python doit disposer d'un `access_token`, d'un `refresh_token`, ou
échanger un code OAuth à usage unique pour en obtenir. Le module sait utiliser
un access token, renouveler celui-ci avec un refresh token après HTTP 401, et
échanger `HTTP_BLOGGER_AUTH_CODE` si le fichier ne contient encore aucun jeton.
Les jetons échangés/renouvelés sont sauvegardés dans le fichier dédié. Aucun
paramètre `key` n'est ajouté à l'URL; le GET utilise `Authorization: Bearer`.

Pour obtenir les jetons, vérifiez d'abord que le `HTTP_BLOGGER_REDIRECT_URI`
est enregistré dans la configuration du client OAuth Google et que le type de
client permet ce redirect URI. Générez l'URL de consentement, ouvrez-la dans un
navigateur avec le compte ayant accès au blog, puis récupérez le paramètre
`code` présent dans l'URL de redirection. Le code est à usage unique :

```powershell
python modules/http_blogger_published_url.py --auth-url
python modules/http_blogger_published_url.py --exchange-code
# Le second appel demande le code sans l'afficher à l'écran.
python modules/http_blogger_published_url.py POST_ID --mock
python modules/http_blogger_published_url.py POST_ID --blog-id BLOG_ID
python main.py --json
```

Le résultat du module comprend `publishedURL` (et son alias `url`), `status`,
`post_id`, `blog_id`, `http_status`, `lookup_status` et la réponse brute `raw`.
Le pipeline appelle déjà ce module après la création Blogger et transmet
`publishedURL` ainsi que le statut au module Google Sheets : l'URL est écrite
en colonne G lorsqu'elle est disponible; une URL absente (par exemple pour un
brouillon) ne vide pas la cellule existante. `HTTP_BLOGGER_BLOG_ID` doit viser
le même blog que `BLOGGER_BLOG_ID`; les credentials et jetons du client HTTP
restent indépendants de ceux utilisés par les autres étapes du pipeline.

## Notes de fidélité

- Le pipeline principal suit : Sheets → Gemini → Unsplash → Google Docs →
  création Blogger → GET Blogger → mise à jour Sheets. Par défaut, le post est
  publié en direct et son URL va en G; avec `BLOGGER_POST_STATUS=DRAFT`, la
  colonne F reçoit `Brouillon` et G reste inchangée. Si un GET d'un post LIVE
  renvoie encore 404 après les reprises, le résultat passe à `pending`, F reçoit
  `Publication en attente`, G n'est pas écrasée et le détail est dans
  `blogger_error`; `blogger_status` conserve le statut demandé/créé et
  `blogger_lookup_status` indique l'état de la lecture HTTP.
- Le filtre renvoie A à H et `__ROW_NUMBER__`, avec limite 1 et tri croissant.
- Les colonnes source sont A=Continent, B=Destination, C=Thème éditorial,
  D=Titre, E=Angle suggéré, F=Status, G=Published URL et H=PartageFB.
- La photo est insérée dans le document et centrée en haut du brouillon Blogger;
  les crédits Unsplash sont conservés dans le document.
- Le module Google Docs importe le HTML par Drive avec le type MIME HTML afin de
  le convertir en document Google Docs.
- La ligne Google Sheets reçoit le statut `Brouillon`; la colonne URL publiée
  n'est pas modifiée tant qu'aucune URL publique n'est disponible.
