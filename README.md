# automate_travel_blogger en Python

Reproduction modulaire du scénario Make `automate_travel_blogger`. Le pipeline lit
une ligne de l'onglet `Articles`, génère un article anglais avec Gemini, cherche
une photo Unsplash, crée un document Google Docs, enregistre un brouillon Blogger,
et marque la ligne Google Sheets comme `Brouillon` sans prétendre qu'un article
non public a une URL publiée.

## Architecture

| Fichier | Module Make | Fonction |
|---|---|---|
| `modules/01_filter_sheets_rows.py` | Google Sheets `filterRows` (1) | Sélectionne une ligne A:H où F est vide, D rempli et H différent de `oui`. |
| `modules/02_generate_article_gemini.py` | Gemini `createACompletionGeminiPro` (2) | Génère un article anglais d'au moins 1 000 mots en HTML. |
| `modules/03_get_unsplash_photo.py` | Unsplash `getRandomPhoto` (4) | Cherche une photo de paysage et ses crédits. |
| `modules/04_create_google_doc.py` | Google Docs `createADocument` (9) | Crée un document dans le dossier Drive cible. |
| `modules/05_create_blogger_draft.py` | Blogger `ActionCreatePost` (5) | Crée le post au statut brouillon. |
| `modules/06_get_blogger_post.py` | HTTP `MakeRequest` (8) | Récupération facultative des données d'un post publié via OAuth2; non appelée pour les brouillons. |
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

Copiez `.env.example` vers `.env` (un `.env` à placeholders est fourni) et complétez :

| Variable | Où l'obtenir / usage |
|---|---|
| `GEMINI_API_KEY` | Google AI Studio; génération de texte Gemini. |
| `UNSPLASH_ACCESS_KEY` | Unsplash Developers, application enregistrée; recherche photo. |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | Google Cloud Console → Identifiants → ID client OAuth de type application de bureau, destiné au script Python. |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | Facultatif : chemin local du JSON du compte de service, utile pour Sheets/Drive. Partagez le tableur et le dossier avec l'adresse e-mail de ce compte. Blogger nécessite un OAuth utilisateur ayant accès au blog. |
| `GOOGLE_SHEETS_ID` / `GOOGLE_SHEET_NAME` | Identifiant du tableur et nom de l'onglet; valeurs du scénario déjà préremplies. |
| `GOOGLE_DRIVE_FOLDER_ID` | ID du dossier Drive; valeur du scénario déjà préremplie. |
| `BLOGGER_BLOG_ID` | Identifiant du blog Traveling; valeur du scénario déjà préremplie. |
| `GOOGLE_TOKEN_FILE` | Chemin du jeton OAuth utilisateur sauvegardé après le premier consentement. |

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

Pour afficher le résultat structuré :

```bash
python main.py --json
```

Le scénario s'arrête explicitement à la première erreur API. Si aucune ligne ne
correspond aux filtres, il se termine normalement sans créer d'article.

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

## Notes de fidélité

- Le pipeline principal suit : Sheets → Gemini → Unsplash → Google Docs →
  brouillon Blogger → mise à jour Sheets. Le GET Blogger est réservé aux posts
  publiés et peut être lancé séparément avec le module 6.
- Le filtre renvoie A à H et `__ROW_NUMBER__`, avec limite 1 et tri croissant.
- Les colonnes source sont A=Continent, B=Destination, C=Thème éditorial,
  D=Titre, E=Angle suggéré, F=Status, G=Published URL et H=PartageFB.
- La photo est insérée dans le document et centrée en haut du brouillon Blogger;
  les crédits Unsplash sont conservés dans le document.
- Le module Google Docs importe le HTML par Drive avec le type MIME HTML afin de
  le convertir en document Google Docs.
- La ligne Google Sheets reçoit le statut `Brouillon`; la colonne URL publiée
  n'est pas modifiée tant qu'aucune URL publique n'est disponible.
