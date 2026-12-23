# Lex·TN — Système intelligent bilingue pour les textes juridiques tunisiens

Projet du module **Bases de Données Avancées** — Master Professionnel en Génie Logiciel, ISIMM (Université de
Monastir). Réalisé par **Abir Farjallah**, encadré par **Dr Nizar Omheni**.

Le système permet de rechercher et d'interroger les textes juridiques tunisiens **en français et en arabe** :

- **RAG** : une question sur le contenu des textes (« Quelle est la durée du préavis de licenciement ? ») reçoit une
  réponse rédigée par un LLM local **à partir des seuls articles retrouvés**, avec leurs références [1], [2]… ;
- **Text-to-SQL** : une question analytique (« Combien de lois relatives au travail entre 2020 et 2025 ? ») est
  traduite en requête SQL, **validée** puis exécutée **en lecture seule** ;
- un **AI Router** choisit automatiquement le moteur ;
- des **réponses à jour** : les articles remplacés par une loi récente (ex. loi n° 2025-9 sur les contrats de
  travail) sont gérés en **versions** ; la réponse s'appuie sur la version en vigueur, l'**ancienne règle** reste
  consultable avec sa date (« applicable avant le 23/05/2025 »), chaque article montre son **historique**, et les
  textes récents non encore intégrés sont signalés (« textes plus récents à vérifier ») ;
- une **traduction française indicative** des articles dont le seul texte officiel est arabe (loi n° 2025-9),
  affichée sous le texte officiel avec la mention « seul le texte arabe publié au JORT fait foi » ;
- une question **en arabe sur un code** (textes disponibles seulement en français) reçoit une réponse en
  **français**, fidèle au texte, avec une note en arabe ;
- un **contrôle des chiffres** : un nombre de la réponse absent des articles cités est signalé à l'utilisateur ;
- un **affichage progressif** : les articles trouvés s'affichent en ~2 s, puis la réponse s'écrit au fur et à
  mesure ; une question déjà posée est servie instantanément (mémoire des réponses, conservée en base même après un
  redémarrage).

> Outil de recherche documentaire : il ne remplace pas un avocat et ne donne pas de conseil juridique.
> Seule la publication au JORT fait foi.

## Rapport, diagrammes et démonstration

| Livrable | Lien |
|---|---|
| Rapport du projet (PDF) | [docs/rapport/Rapport_LexTN.pdf](docs/rapport/Rapport_LexTN.pdf) |
| Diagrammes UML et base de données (fichiers draw.io + images) | [docs/diagrammes](docs/diagrammes) |
| Vidéo de démonstration (Google Drive) | [Voir la vidéo sur Google Drive](https://drive.google.com/file/d/1U0cfgDsrA6jqbknTwzdsN6PJ6w2xeg-A/view?usp=sharing) |

## Architecture

```
Utilisateur (FR / AR)
        │
Interface Web (React, RTL pour l'arabe)            frontend/
        │
FastAPI ── AI Router (règles + LLM)                backend/app/api, services/router.py
   ├── RAG Engine                                     services/rag.py, retrieval.py, reranker.py
   │      recherche sémantique (pgvector, bge-m3) par défaut ;
   │      lexicale (tsvector) et hybride (fusion RRF + reranking) comparées (F9)
   │      + filtres de métadonnées → LLM → réponse citée
   └── Text-to-SQL : LLM → validateur SQL → rôle         services/text_to_sql.py, sql_validator.py
          PostgreSQL en lecture seule
        │
PostgreSQL 15 + pgvector (relationnel + lexical + vectoriel)     backend/app/db/
LLM local Ollama (Qwen2.5)                                        aucune API payante
```

| Composant | Choix (section 9 du cahier des charges) |
|---|---|
| Base de données | PostgreSQL 15 + pgvector 0.8 (HNSW) + `tsvector` (FR racinisé, AR normalisé) |
| Embeddings | `BAAI/bge-m3` (1024 dimensions, multilingue FR/AR) |
| Reranking (F9) | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (multilingue) |
| LLM | Qwen2.5 via **Ollama**, exécuté en local : `qwen2.5:3b` pour la rédaction, `qwen2.5-coder:3b` pour la génération SQL (configurables) |
| Orchestration | LangChain (découpage des textes, appels au LLM) |
| Backend / Frontend | FastAPI / React (Vite) |
| Conteneurisation | Docker Compose |

## Corpus

| Contenu | Source | Usage |
|---|---|---|
| 8 codes consolidés (travail, pénal, douanes, route, TVA, IRPP-IS, droits et procédures fiscaux, enregistrement et timbre) — 1 873 articles | lois.tn | RAG (texte intégral) |
| Constitution 2022 en **français** (142 articles) et en **arabe** (142 articles) | lois.tn / Wikisource (texte du JORT n° 92 du 18/08/2022) | RAG bilingue |
| Métadonnées de 6 241 textes : 1 211 lois, 116 lois organiques, 174 décrets-lois, 3 805 décrets, 757 décrets gouvernementaux, 178 décrets présidentiels (titre, type, référence, date, domaine) | lois.tn (pages de recherche) | Text-to-SQL, recherche classique |
| 1 872 liens entre textes (modifie, abroge, application de, cite, promulgue, traduction de) | extraits des articles et des titres | `legal_reference` |

Au total : **6 251 documents, 2 157 articles, 2 980 passages indexés**.

La collecte respecte le `robots.txt` de lois.tn (aucune page `?lang=`), avec une pause entre deux requêtes.

## Installation (Windows, sans Docker)

Prérequis : Python 3.12, PostgreSQL 15 avec l'extension **pgvector**, Node.js ≥ 20, [Ollama](https://ollama.com).

```powershell
# 1. Configuration : copier infra/.env.example en infra/.env et renseigner POSTGRES_PASSWORD
copy infra\.env.example infra\.env

# 2. Environnement Python
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 3. Base de données : création, schéma, migrations, rôle en lecture seule
python scripts\00_setup_database.py

# 4. Corpus (les fichiers JSON sont déjà fournis dans data/raw ; ces commandes les régénèrent)
python scripts\01_scrape_codes.py
python scripts\01b_scrape_constitution.py
python scripts\01c_scrape_metadata.py          # ~20 min (pause entre les pages)

# 5. Chargement, indexation (embeddings, ~20-30 min sur CPU), liens entre textes
python scripts\02_load_into_db.py
python scripts\03_chunk_and_embed.py
python scripts\05_extract_references.py

# 5 bis. Lois modificatives (versions d'articles) et titres vectorisés
python scripts\07_load_amendment.py            # data/raw/amendments/*.json (ex. loi n° 2025-9)
python scripts\03_chunk_and_embed.py           # indexe les nouvelles versions
python scripts\08_embed_titles.py              # ~36 min sur CPU (facultatif)
#    Nouvelle loi : python scripts\01d_extract_jort_amendment.py texte_jort.pdf sortie.json ... (voir l'aide)

# 6. LLM local
ollama pull qwen2.5:3b
ollama pull qwen2.5-coder:3b

# 7. API  -> http://localhost:8000/docs
#    « python -m uvicorn » plutôt que « uvicorn » : Windows (Smart App Control /
#    Device Guard) peut bloquer le lanceur uvicorn.exe, non signé.
set HF_HUB_OFFLINE=1
python -m uvicorn app.main:app --port 8000

# 8. Interface (autre terminal)  -> http://localhost:5173
cd ..\frontend
npm install
npm run dev
```

Test rapide de la recherche en ligne de commande :

```powershell
python scripts\04_test_recherche_rag.py "préavis de licenciement"
python scripts\04_test_recherche_rag.py "ما هي شروط الترشح لرئاسة الجمهورية؟"
```

## Installation avec Docker

```bash
cd infra
cp .env.example .env            # renseigner POSTGRES_PASSWORD, READONLY_PASSWORD, SECRET_KEY, ADMIN_PASSWORD
docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:3b
docker compose exec ollama ollama pull qwen2.5-coder:3b
docker compose exec backend python scripts/00_setup_database.py
docker compose exec backend python scripts/02_load_into_db.py
docker compose exec backend python scripts/03_chunk_and_embed.py
docker compose exec backend python scripts/05_extract_references.py
```

Interface : http://localhost:8080 — API : http://localhost:8000/docs

## Tests et évaluation

```powershell
cd backend
python -m pytest tests                 # validateur SQL, routeur, découpage, prompt, rôle en lecture seule
python scripts\06_evaluate.py          # protocole de la section 12 -> docs/evaluation/resultats.md
python scripts\06_evaluate.py --skip-llm   # retrieval et routeur seulement (sans Ollama)
```

### Résultats (jeu de test de 80 questions FR/AR, évaluation du 18/12/2026)

| Volet | Résultat |
|---|---|
| Recherche sémantique — Hit@1 / Hit@5 / MRR@10 | 0,91 / 0,98 / 0,94 (FR 0,88 / 0,97 · AR 0,95 / 1,00) — meilleure des 4 stratégies comparées (F9) |
| RAG — réponses citant une source attendue | **0,83** (FR 0,85 · AR 0,80) ; sans support documentaire : 0,11 |
| RAG — contrôle des chiffres | 3 réponses sur 54 contiennent un nombre absent des sources : toutes signalées à l'utilisateur |
| Text-to-SQL — exactitude d'exécution | 0,85 (FR 0,83 · AR 0,88) |
| AI Router — bon moteur choisi | 1,00 |
| Sécurité — requêtes adverses bloquées | 6 / 6, base intacte |
| Temps médian | recherche 0,4 s · Text-to-SQL 7,9 s · RAG 41 s (CPU, sans GPU) |

Détail : [résultats](docs/evaluation/resultats.md) · [analyse des erreurs et limites](docs/evaluation/analyse.md).

## Sécurité (section 11)

- **Double protection du Text-to-SQL** : validateur applicatif (une seule instruction, SELECT uniquement, analyse
  syntaxique `sqlglot`, tables autorisées, fonctions système interdites, LIMIT ajouté) **et** rôle PostgreSQL
  `readonly_text_to_sql` limité à `SELECT` sur trois tables, en transaction en lecture seule, avec délai maximal.
- **Injection de prompt** : instructions système séparées des données ; passages et question placés dans des blocs
  balisés et déclarés comme données ; un passage ne peut pas fermer son bloc.
- **Réponses sourcées** : le LLM ne reçoit que les passages retrouvés ; chaque citation est vérifiée ; une réponse
  sans citation est signalée ; en l'absence de passage pertinent, le système le dit au lieu d'inventer.
- **Traçabilité** : chaque requête est journalisée dans `evaluation_log`.
- **Secrets** : `infra/.env` n'est jamais versionné.
- **Administration** séparée du site public (adresse `#/admin`, non affichée) : connexion par identifiant et mot de
  passe (empreinte PBKDF2-SHA256 salée), jeton de session signé (HMAC) à durée limitée.

## Structure du dépôt

```
backend/
  app/api/          endpoints FastAPI (ask, search, documents, admin, health)
  app/services/     router, rag, retrieval, reranker, text_to_sql, sql_validator, llm, embeddings, indexing,
                    amendments, history, recent, text_cleaning, auth...
  app/db/           schema.sql, migrations/
  scripts/          00 base · 01 collecte · 01d loi du JORT · 02 chargement · 03 indexation · 04 test
                    05 liens · 06 évaluation · 07 lois modificatives · 08 titres vectorisés
  tests/            tests pytest
frontend/           interface React bilingue
data/raw/           corpus collecté (JSON) ; amendments/ = lois modificatives extraites du JORT
data/evaluation/    jeu de questions de test FR / AR
docs/               rapport (PDF), diagrammes, dictionnaire des données, documentation technique,
                    guide utilisateur, résultats
infra/              docker-compose.yml, .env.example
```

Documentation : [dictionnaire des données](docs/dictionnaire_donnees.md) ·
[documentation technique](docs/documentation_technique.md) · [guide utilisateur](docs/guide_utilisateur.md) ·
[résultats de l'évaluation](docs/evaluation/resultats.md) · [analyse](docs/evaluation/analyse.md)
