Crée un projet Python complet, modulaire et prêt à l'emploi qui reproduit fidèlement le scénario Make `automate_travel_blogger` à partir du fichier `automate_travel_blogger.blueprint.json` ci-dessous.

### Architecture et exigences du projet
1. **Un fichier Python par module du scénario** (dans un dossier `modules/` ou `src/modules/`), respectant l'ordre d'exécution du flux :
   - `01_filter_sheets_rows.py` : Module `google-sheets:filterRows` (ID 1). Lit le Google Sheet `1b6nBNpwBkSod-cgCm4ibDtKx6n33V80oqw9xP5DJsNM` (onglet `Articles`, limite `1`, tri croissant par numéro de ligne) et filtre les lignes où : la colonne `F` (`Status`) est vide/inexistante, la colonne `D` (`Article title`) n'est pas vide, et la colonne `H` (`PartageFB`) est différente de `"oui"`. Retourne les colonnes A à H ainsi que le numéro de ligne (`__ROW_NUMBER__`).
   - `02_generate_article_gemini.py` : Module `gemini-ai:createACompletionGeminiPro` (ID 2). Utilise le modèle `gemini-3.5-flash-lite` avec le `system_instruction` en français (HTML propre avec `<h2>`, `<h3>`, `<p>`, `<ul>`, sans `<html>`, `<body>` ni balises ```` ```html ````) et le prompt utilisateur demandant un article de voyage complet en ANGLAIS (minimum 1 000 mots) basé sur le titre, la destination, le continent, le thème éditorial et l'angle suggéré.
   - `03_get_unsplash_photo.py` : Module `unsplash:getRandomPhoto` (ID 4). Recherche 1 photo paysage (`orientation="landscape"`) avec la requête `"{destination} landscape"` et extrait `urls.regular` (ainsi que les informations d'attribution si disponibles).
   - `04_create_google_doc.py` : Module `google-docs:createADocument` (ID 9). Crée un document Google Docs nommé selon le titre de l'article (`D`) dans le dossier cible `10h6wxp52QjoMFJe0tGfc1h5l9G_R2iOz` (chemin `TRAVELBLOGARTICLE/travel`), contenant le bloc séparateur image (`[https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEgfaG3cdd9rWiKNwJqJyBufyAju-Pav2QN48rw61Hr9P_U_XGFu1gh4hzxNmjXXsf_mUYFnaPBE7_mZxuIqj4DmLJVu_6GZnYm6R4imMUTDAzhmDIjqXE1aPQ4y8H6hxYugaefwAqcyjqjb0I2Ap_Ksgd45Hm0dmhHnYOqP5ztL5d5_4VGQoPtVEcoGpVw/s1600/ME.png](https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEgfaG3cdd9rWiKNwJqJyBufyAju-Pav2QN48rw61Hr9P_U_XGFu1gh4hzxNmjXXsf_mUYFnaPBE7_mZxuIqj4DmLJVu_6GZnYm6R4imMUTDAzhmDIjqXE1aPQ4y8H6hxYugaefwAqcyjqjb0I2Ap_Ksgd45Hm0dmhHnYOqP5ztL5d5_4VGQoPtVEcoGpVw/s1600/ME.png)`), l'URL de la photo Unsplash et le HTML généré.
   - `05_create_blogger_draft.py` : Module `blogger:ActionCreatePost` (ID 5). Crée un brouillon (`status="draft"`) sur le blog ID `7160275187958094436` ("Traveling") avec le titre (`D`), l'image centrée en en-tête et le contenu HTML généré. Retourne l'ID du post créé.
   - `06_get_blogger_post.py` : Module `http:MakeRequest` (ID 8). Effectue une requête `GET` authentifiée sur `[https://www.googleapis.com/blogger/v3/blogs/7160275187958094436/posts/](https://www.googleapis.com/blogger/v3/blogs/7160275187958094436/posts/){post_id}` et récupère les données du post (notamment `url`).
   - `07_update_sheets_row.py` : Module `google-sheets:updateRow` (ID 6). Met à jour la ligne correspondante dans l'onglet `Articles` du tableur `1b6nBNpwBkSod-cgCm4ibDtKx6n33V80oqw9xP5DJsNM` en définissant la colonne `F` (index 5 / `Status`) sur `"Publié"` et la colonne `G` (index 6 / `Published URL`) sur l'URL récupérée à l'étape précédente.
   - Un orchestrateur principal `main.py` qui enchaîne tous les modules de bout en bout avec gestion claire des erreurs et logs lisibles.

2. **Documentation ligne par ligne** :
   - Chaque fichier `.py` doit être commenté **ligne par ligne** (en français, clair et précis) pour expliquer ce que fait chaque ligne ou instruction.

3. **Fichier `.env` (et `.env.example`)** :
   - Crée un fichier `.env` contenant toutes les clés API, identifiants OAuth2 / Service Account, IDs de tableur, ID de dossier Drive, ID de blog Blogger et clé Gemini / Unsplash avec des placeholders explicites (ex: `GEMINI_API_KEY=VOTRE_CLE_GEMINI_ICI`) à remplir par l'utilisateur.

4. **Fichier `setup` exécutable** :
   - Crée un fichier `setup.sh` (rendu exécutable) ainsi qu'un `requirements.txt` permettant :
     1) D'installer automatiquement l'environnement virtuel et les dépendances ;
     2) D'exécuter le scénario complet (`./setup.sh run` ou `python main.py`) ;
     3) De tester chaque module individuellement fichier par fichier avec des données de test ou en mode pas-à-pas (`./setup.sh test-module <numero_ou_nom>` ou arguments CLI `--module` / `--mock`).

5. **Fichier `README.md`** :
   - Explique l'architecture du projet, comment obtenir et renseigner chaque clé dans `.env`, comment lancer le script `setup`, comment tester chaque module séparément et comment exécuter le pipeline complet.

Voici le blueprint JSON de référence :
```json
<COLLEZ CONTENU DE ICI LE automate_travel_blogger.blueprint.json>