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
| `plagiarism_checker.py` | Vérification locale | Compare les paragraphes générés aux articles publiés du corpus local avec des n-grammes. |
| `modules/03_get_unsplash_photo.py` | Unsplash `getRandomPhoto` (4) | Cherche une photo de paysage et ses crédits. |
| `modules/04_create_google_doc.py` | Google Docs `createADocument` (9) | Crée un document dans le dossier Drive cible. |
| `modules/05_create_blogger_draft.py` | Blogger `ActionCreatePost` (5) | Crée un post `LIVE` par défaut ou `DRAFT` selon la configuration. |
| `modules/06_get_blogger_post.py` | HTTP `MakeRequest` (8) | Adaptateur du pipeline vers le client HTTP Blogger utilisant le jeton Google partagé. |
| `modules/http_blogger_published_url.py` | Client HTTP | GET Blogger v3 avec `token.json`; retourne `publishedURL`, `status` et la réponse brute. |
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

| Variable | Définie dans / source de vérité | Lecteur et format / rôle |
|---|---|---|
| `GEMINI_API_KEY` | `.env.<profil>` local; secret GitHub commun `GEMINI_API_KEY` | `modules/02_generate_article_gemini.py`; clé Google AI Studio. |
| `UNSPLASH_ACCESS_KEY` | `.env.<profil>`; secret GitHub commun `UNSPLASH_ACCESS_KEY` | `modules/03_get_unsplash_photo.py`; clé d'application Unsplash. |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | `.env` ou `.env.<profil>` local; identifiants client OAuth Desktop | `modules/common.py`; uniquement pour l'autorisation interactive initiale, pas des secrets Actions séparés. |
| `GOOGLE_TOKEN_FILE` | `.env.<profil>`; `token.json` dans Actions | `modules/common.py`; chemin du jeton OAuth utilisateur partagé entre Sheets, Drive, Docs et Blogger. |
| `GOOGLE_OAUTH_ALLOW_INTERACTIVE` | `.env.<profil>` local (`true` par défaut); fichier CI généré (`false`) | `modules/common.py`; booléen, interdit le navigateur sur le runner. |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | `.env.<profil>` local; fichier CI généré si le secret facultatif est fourni | `modules/common.py`; chemin JSON facultatif pour Sheets/Drive, jamais utilisé pour Blogger. |
| `GOOGLE_SHEETS_ID` / `GOOGLE_SHEET_NAME` | `.env.<profil>`; secrets GitHub `<PREFIX>_SHEET_ID` / `<PREFIX>_SHEET_NAME` | Modules `01_filter_sheets_rows.py` et `07_update_sheets_row.py`; ID du tableur et nom exact d'onglet. |
| `GOOGLE_DRIVE_FOLDER_ID` | `.env.<profil>`; secret GitHub `<PREFIX>_DRIVE_FOLDER_ID` | `modules/04_create_google_doc.py`; ID du dossier cible. |
| `BLOGGER_BLOG_ID` | `.env.<profil>`; secret GitHub `<PREFIX>_BLOG_ID` | `main.py`, `modules/05_create_blogger_draft.py` et client HTTP Blogger; ID du même blog. |
| `BLOGGER_POST_STATUS` | `.env.<profil>`; secret GitHub facultatif `<PREFIX>_BLOGGER_POST_STATUS` | `modules/05_create_blogger_draft.py`; `LIVE` par défaut ou `DRAFT`. |
| `PLAGIARISM_CORPUS_PATH` | `.env.<profil>` ou environnement; `data/published_articles.json` par défaut | `plagiarism_checker.py`; chemin du corpus JSON local des articles publiés. |
| `BLOGGER_HTTP_TIMEOUT` / `BLOGGER_HTTP_RETRIES` | `.env.<profil>`; workflow écrit `40` et `2` | Client HTTP Blogger; secondes positives et nombre entier de reprises nul ou supérieur. |
| `PUBLISH_INTERVAL_MINUTES` | `.env.<profil>`; workflow écrit `60` | `scheduler.py`; minutes, 60 par défaut (minimum 1). |
| `BLOG_PROFILE` | Argument `--profile`, variable shell ou matrice Actions | `main.py`, `scheduler.py`, `modules/common.py` et `setup.sh`; sélectionne `.env.<profil>`. |

`TRAVEL_*` et `AUTOMAINTENANCE_*` sont uniquement des **noms de secrets
GitHub**. Le workflow les traduit en variables génériques ci-dessus; le code
Python ne lit aucun préfixe de profil. Le fichier d'environnement est chargé
sans écraser les variables déjà exportées par l'environnement du processus.
`GOOGLE_API_KEY`, `REFRESH_TOKEN` et `ACCESS_TOKEN` ne sont pas lus par le
projet; ne les configurez pas. `GEMINI_API_KEY` est le nom effectif de la clé
Gemini.

### Ajouter un profil de blog

Pour ajouter un blog sans modifier le dépôt, copiez `.env.example` vers
`.env.<nom_blog>` (par exemple `.env.automaintenance`) et renseignez au minimum
`GOOGLE_SHEETS_ID`, `GOOGLE_SHEET_NAME`, `GOOGLE_DRIVE_FOLDER_ID` et
`BLOGGER_BLOG_ID`, ainsi que les clés API. Les identifiants OAuth Desktop ne
sont nécessaires localement que pour créer un nouveau `token.json`. Ce fichier
est l'unique configuration du profil;
les variables exportées dans l'environnement du processus ont priorité sur lui.
Les fichiers `.env` et `.env.*` sont ignorés par Git.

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

Activez les API correspondantes dans Google Cloud, configurez l'écran de
consentement OAuth et utilisez un seul client OAuth « Application de bureau ».
L'autorisation locale utilise automatiquement une redirection loopback
`127.0.0.1` sur un port disponible; aucun callback Make/Web n'est requis. Le
jeton utilisateur comprend les scopes Sheets, Drive, Docs et Blogger et est
réutilisé par tous les modules, y compris le GET Blogger. Un compte de service
reste facultatif pour Sheets/Drive uniquement. Ne partagez pas `.env`,
`token.json` ou le fichier JSON de compte de service.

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
Le runner désactive le flux OAuth interactif : si `token.json` manque ou n'est
pas utilisable, l'exécution échoue explicitement au lieu d'attendre l'ouverture
d'un navigateur. Le renouvellement normal par `refresh_token` reste activé.

Ajoutez ces **Actions repository secrets** communs dans les paramètres GitHub :

| Secret | Contenu |
|---|---|
| `GEMINI_API_KEY` | Clé API Gemini. |
| `UNSPLASH_ACCESS_KEY` | Clé API Unsplash. |
| `GOOGLE_TOKEN_JSON_BASE64` | `token.json` encodé en base64, avec `refresh_token`, `client_id`, `client_secret` et les scopes Sheets/Drive/Docs/Blogger. C'est l'unique credential OAuth utilisateur requis par Actions. |
| `GOOGLE_SERVICE_ACCOUNT_JSON_BASE64` | Facultatif : JSON de compte de service encodé en base64 pour Sheets/Drive; le jeton utilisateur reste requis pour Blogger. |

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

Le workflow décode le jeton, valide les champs nécessaires, crée uniquement
`.env.<profil>` à partir des secrets du blog et exécute
`./setup.sh run <profil>`. Le code OAuth interactif est désactivé sur le runner. Aucun secret
`HTTP_BLOGGER_ENV_BASE64`, `GOOGLE_OAUTH_CLIENT_ID` ou
`GOOGLE_OAUTH_CLIENT_SECRET` distinct n'est utilisé par Actions : les
identifiants client utilisés pour le refresh sont déjà dans `token.json`.
Après validation du nouveau workflow, supprimez ces anciens secrets s'ils
existent dans les paramètres Actions du dépôt.

Encodez puis transmettez `token.json` directement à `gh` sans afficher son
contenu. Sous Windows PowerShell, après authentification `gh auth login` :

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path .\token.json))) |
  gh secret set GOOGLE_TOKEN_JSON_BASE64 --repo abdelwahedmodest/projet_scenario_make_remote
```

Si vous utilisez un compte de service pour Sheets/Drive, encodez-le de la même
façon :

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path .\service-account.json))) |
  gh secret set GOOGLE_SERVICE_ACCOUNT_JSON_BASE64 --repo abdelwahedmodest/projet_scenario_make_remote
```

Ajoutez les autres secrets par GitHub → Settings → Secrets and variables →
Actions; ces commandes ouvrent une saisie interactive, sans placer les valeurs
dans l'historique du terminal :

```powershell
gh secret set GEMINI_API_KEY --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set UNSPLASH_ACCESS_KEY --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set TRAVEL_SHEET_ID --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set TRAVEL_SHEET_NAME --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set TRAVEL_DRIVE_FOLDER_ID --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set TRAVEL_BLOG_ID --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set AUTOMAINTENANCE_SHEET_ID --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set AUTOMAINTENANCE_SHEET_NAME --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set AUTOMAINTENANCE_DRIVE_FOLDER_ID --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set AUTOMAINTENANCE_BLOG_ID --repo abdelwahedmodest/projet_scenario_make_remote
```

Ajoutez `TRAVEL_BLOGGER_POST_STATUS` et/ou
`AUTOMAINTENANCE_BLOGGER_POST_STATUS` uniquement si vous ne voulez pas le
défaut `LIVE`. Pour un premier essai prudent, définissez ces secrets à `DRAFT`,
puis remettez-les à `LIVE` ou supprimez-les après validation. Validez chaque
profil en déclenchant le workflow :

```powershell
gh secret set TRAVEL_BLOGGER_POST_STATUS --repo abdelwahedmodest/projet_scenario_make_remote
gh secret set AUTOMAINTENANCE_BLOGGER_POST_STATUS --repo abdelwahedmodest/projet_scenario_make_remote
```

```powershell
gh workflow run travel-publisher.yml --repo abdelwahedmodest/projet_scenario_make_remote -f profile=travel
gh run list --repo abdelwahedmodest/projet_scenario_make_remote --workflow travel-publisher.yml --limit 5
gh run watch RUN_ID --repo abdelwahedmodest/projet_scenario_make_remote --exit-status
```

Remplacez `travel` par `automaintenance` pour vérifier l'autre profil. Le
workflow ne journalise pas les valeurs des credentials. L'ancien fichier local
ignoré `modules/.env.http_blogger` n'est plus lu; supprimez-le après avoir
vérifié le nouveau jeton et révoquez l'ancien client OAuth s'il n'est plus
utilisé ailleurs.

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

## Authentification Blogger et mise en route

Le client HTTP Blogger lit désormais `BLOGGER_BLOG_ID` dans le même profil et
appelle `google_credentials()` comme les modules Google API. Le refresh d'un
jeton expiré est sauvegardé atomiquement dans `GOOGLE_TOKEN_FILE`; un HTTP 401
déclenche un seul refresh forcé et un nouvel essai. Les erreurs HTTP affichent
le message Google (`error.message`) au lieu de perdre le corps de réponse.
`HTTP_BLOGGER_CLIENT_ID`, `HTTP_BLOGGER_CLIENT_SECRET`,
`HTTP_BLOGGER_AUTH_URI`, `HTTP_BLOGGER_TOKEN_URI`, `HTTP_BLOGGER_SCOPE`,
`HTTP_BLOGGER_REDIRECT_URI`, `HTTP_BLOGGER_ALLOWED_ORIGIN`,
`HTTP_BLOGGER_BLOG_ID`, `HTTP_BLOGGER_TIMEOUT`,
`HTTP_BLOGGER_REFRESH_TOKEN`, `HTTP_BLOGGER_ACCESS_TOKEN`,
`HTTP_BLOGGER_AUTH_CODE` et `HTTP_BLOGGER_ENV_BASE64` sont obsolètes et ne
sont plus lus. Le scope HTTP séparé et le callback Make ne sont donc plus
nécessaires. Un `redirect_uri_mismatch` durant l'ancien échange de code venait
du fait que le callback n'était pas exactement celui autorisé pour le client
et l'échange; le flux Desktop utilise maintenant son callback loopback géré par
Google. Un `invalid_client`/`invalid_grant` au refresh indique généralement
que le refresh token ne correspond pas au client OAuth qui l'a émis. Le nouveau
flux évite ce mélange en stockant le token avec l'identité de son propre client.
Vérification du dépôt local : `token.json` utilise le même client que
`GOOGLE_OAUTH_CLIENT_ID` dans les profils, tandis que le client
`HTTP_BLOGGER_CLIENT_ID` correspond au client Web local `abc.json`; le
secret `HTTP_BLOGGER_CLIENT_SECRET` ne correspond pas au secret de ce client
Web, et `HTTP_BLOGGER_REDIRECT_URI` n'est pas enregistré parmi ses redirections.
Ces écarts confirment les causes possibles des erreurs `invalid_client` /
`redirect_uri_mismatch` de l'ancien flux. À l'inverse, l'ID et le secret de
`token.json` correspondent à `GOOGLE_OAUTH_CLIENT_ID` et
`GOOGLE_OAUTH_CLIENT_SECRET` dans les trois configurations `.env` locales.
Ces comparaisons n'exposent pas les identifiants.
Le dossier de travail contient aussi un fichier local `abc.json` de type client OAuth Web;
il n'est pas lu par le code et n'est pas le client Desktop à utiliser pour
`InstalledAppFlow`. Il est désormais ignoré par Git; ne le publiez pas et
révoquez ce client s'il n'est plus utilisé par un autre service.

### Création et validation du jeton local (PowerShell)

1. Copiez `.env.example` vers le profil seulement si ce profil n'existe pas,
   puis renseignez les clés Gemini/Unsplash, les IDs, le client OAuth Desktop
   et `GOOGLE_TOKEN_FILE=token.json`. La commande n'écrase pas un profil
   existant. Ne recopiez pas les anciennes clés HTTP.

```powershell
if (-not (Test-Path .\.env.travel)) { Copy-Item .\.env.example .\.env.travel }
```

2. Si le jeton existant est invalide ou lié à un autre client, mettez-le de
   côté avant de refaire le consentement (la sauvegarde est ignorée par Git et
   reste sensible) :

```powershell
if (Test-Path .\token.json) {
  Rename-Item .\token.json ("token.json.old-" + (Get-Date -Format "yyyyMMddHHmmss"))
}
```

3. Installez les dépendances et ouvrez le consentement OAuth du profil voulu :

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:BLOG_PROFILE = "travel"
.\.venv\Scripts\python.exe -c "from modules.common import google_credentials; google_credentials()"
```

Le navigateur doit être connecté au compte Google qui a accès au blog et aux
ressources Google. Le flux nécessite un client Desktop et autorise les scopes
Sheets, Drive, Docs et Blogger. Le fichier `token.json` contient un refresh
token; gardez-le privé.

4. Vérifiez la présence du refresh token sans l'afficher, puis testez son
   renouvellement :

```powershell
.\.venv\Scripts\python.exe -c "import json; d=json.load(open('token.json', encoding='utf-8')); assert d.get('refresh_token'); print('refresh_token présent')"
.\.venv\Scripts\python.exe -c "from modules.common import google_credentials; google_credentials(force_refresh=True); print('refresh OAuth OK')"
```

5. Lancez d'abord un parcours simulé sans appels externes. Pour un test réel,
   définissez temporairement `DRAFT` pour éviter une publication publique :

```powershell
.\.venv\Scripts\python.exe main.py --profile travel --mock --json
$env:BLOGGER_POST_STATUS = "DRAFT"
.\.venv\Scripts\python.exe main.py --profile travel --json
Remove-Item Env:BLOGGER_POST_STATUS
```

Le mode réel peut créer un document et un post brouillon, puis modifier la
ligne de la feuille; vérifiez les IDs du profil avant de l'exécuter.
Remplacez `travel` par `automaintenance` pour tester ce profil.

## Notes de fidélité

- Le pipeline principal suit : Sheets → Gemini → Unsplash → Google Docs →
  création Blogger → GET Blogger → mise à jour Sheets. Par défaut, le post est
  publié en direct et son URL va en G; avec `BLOGGER_POST_STATUS=DRAFT`, la
  colonne F reçoit `Brouillon` et G reste inchangée. Si un GET d'un post LIVE
  renvoie encore 404 après les reprises, le résultat passe à `pending`, F reçoit
  `Publication en attente`, G n'est pas écrasée et le détail est dans
  `blogger_error`; `blogger_status` conserve le statut demandé/créé et
  `blogger_lookup_status` indique l'état de la lecture HTTP.
- Après Gemini, les paragraphes sont comparés au corpus local avec une similarité
  cosinus sur les bigrammes/trigrammes (seuil par défaut : 0,25). Un article
  détecté comme similaire n'est jamais publié automatiquement : il est enregistré
  comme brouillon Blogger, la ligne Sheets passe à `Plagiat à vérifier` et une
  colonne `Plagiat` contenant `À vérifier` est ajoutée à droite si elle n'existe pas.
  Les colonnes déjà présentes ne sont pas déplacées.
  Après révision du brouillon et du sujet source, l'opérateur peut vider le statut
  F pour autoriser une nouvelle génération. Les articles dont Blogger confirme une URL
  publique sont ajoutés à `data/published_articles.json`; ce fichier est ignoré
  par Git. Sur un runner CI éphémère, configurez `PLAGIARISM_CORPUS_PATH` vers
  un stockage persistant pour conserver l'historique entre les exécutions.
- Le filtre renvoie A à H et `__ROW_NUMBER__`, avec limite 1 et tri croissant.
- Les colonnes source sont A=Continent, B=Destination, C=Thème éditorial,
  D=Titre, E=Angle suggéré, F=Status, G=Published URL et H=PartageFB. La colonne
  `Plagiat` est ajoutée à droite des colonnes existantes lors de la mise à jour.
- La photo est insérée dans le document et centrée en haut du brouillon Blogger;
  les crédits Unsplash sont conservés dans le document.
- Le module Google Docs importe le HTML par Drive avec le type MIME HTML afin de
  le convertir en document Google Docs.
- La ligne Google Sheets reçoit le statut `Brouillon`; la colonne URL publiée
  n'est pas modifiée tant qu'aucune URL publique n'est disponible.
