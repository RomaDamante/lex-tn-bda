# Documentation technique

Ce document décrit l'architecture, les modules et les choix techniques du système. L'installation est décrite
dans le [README](../README.md) et le modèle de données dans le [dictionnaire des données](dictionnaire_donnees.md).

## 1. Vue d'ensemble

```
             ┌──────────────────────────────┐
             │ Interface React (FR / AR)    │  Assistant · Recherche · Corpus · Administration
             └──────────────┬───────────────┘
                            │ HTTP/JSON
             ┌──────────────▼───────────────┐
             │ FastAPI                      │  /api/ask /api/search /api/documents /api/admin ...
             │   AI Router (règles + LLM)   │
             └───────┬──────────────┬───────┘
                     │              │
          ┌──────────▼───┐    ┌─────▼──────────┐
          │ RAG Engine   │    │ Text-to-SQL    │
          │ retrieval    │    │ LLM → SQL      │
          │ reranking    │    │ validateur     │
          │ LLM + cit.   │    │ rôle lecture   │
          └──────┬───────┘    └─────┬──────────┘
                 │                  │
          ┌──────▼──────────────────▼──────┐     ┌──────────────────┐
          │ PostgreSQL 15 + pgvector       │     │ Ollama (Qwen2.5) │
          │ relationnel · tsvector · HNSW  │     │ LLM local        │
          └────────────────────────────────┘     └──────────────────┘
```

Séparation des couches (contrainte de maintenabilité, section 10) :

| Couche | Dossier | Rôle |
|---|---|---|
| Présentation | `frontend/src` | Interface bilingue, mise en page RTL, citations cliquables |
| API | `backend/app/api` | Validation des entrées (Pydantic), routage HTTP, contrôle d'accès administrateur |
| IA / métier | `backend/app/services` | Routeur, RAG, recherche, Text-to-SQL, LLM, embeddings, indexation |
| Données | `backend/app/db`, `backend/scripts` | Schéma, migrations, collecte, chargement, indexation |

## 2. Chaîne de traitement des données

| Script | Rôle |
|---|---|
| `00_setup_database.py` | Crée la base, applique `schema.sql` ou les migrations manquantes, crée le rôle `readonly_text_to_sql` et vérifie qu'il ne peut pas écrire |
| `01_scrape_codes.py` | Collecte les 8 codes de lois.tn ; numéro d'article lu dans le lien `#art-N` ; détection des articles abrogés et des sous-numéros (6-4, 53-2) |
| `01b_scrape_constitution.py` | Constitution 2022 FR (pages HTML des chapitres) et AR (Wikisource, révision figée) ; contrôle : 142 articles dans chaque langue |
| `01c_scrape_metadata.py` | Métadonnées des lois et décrets (pages de recherche de lois.tn) ; domaine déduit des catégories |
| `02_load_into_db.py` | Chargement idempotent (unicité de `source_url`) ; `--replace` pour remplacer les articles |
| `03_chunk_and_embed.py` | Découpage (LangChain `RecursiveCharacterTextSplitter`, 1 000 caractères, chevauchement 150, ponctuation FR et AR) puis embeddings bge-m3, enregistrés par lots (reprise possible) |
| `04_test_recherche_rag.py` | Test en ligne de commande de la recherche sémantique |
| `05_extract_references.py` | Liens entre textes (`legal_reference`) |
| `06_evaluate.py` | Protocole d'évaluation (section 12) |
| `01d_extract_jort_amendment.py` | Extraction d'une loi modificative depuis le PDF arabe du JORT : reconstruction du texte de droite à gauche caractère par caractère (PyMuPDF), remise à l'endroit des chiffres et des parenthèses, suppression des en-têtes et notes ; découpage en articles de la loi et en articles du code (« الفصل 6-4 (جديد) », « 30 مكرر » → `30 bis`) ; sortie JSON à relire |
| `07_load_amendment.py` | Application des lois modificatives (`data/raw/amendments/*.json`, ordre chronologique) : clôture de l'ancienne version (`valid_to`), insertion de la nouvelle (`valid_from`, `amended_by_document_id`, `previous_version_id`), notes de modification partielle, lien `modifie`. Idempotent. Relancer ensuite `03_chunk_and_embed.py` |
| `08_embed_titles.py` | Vectorisation des titres des 6 251 textes (`title_embedding`, ~36 min sur CPU, reprise possible) |

Le texte vectorisé est préfixé par « *titre du document* - *numéro d'article* : » pour que le vecteur porte le
contexte du passage ; la colonne `content` garde le texte brut affiché à l'utilisateur. Pour une version issue
d'une loi modificative, le titre de cette loi est ajouté au préfixe (« Code du travail - Article 6-4 (Loi n° 2025-9
… contrats de travail …) ») : il aide à retrouver un article rédigé en arabe à partir d'une question en français.

Les caractères de la zone d'usage privé Unicode produits par certaines polices (chadda et damma du JORT, puce
Symbol) sont remplacés à l'extraction et au chargement (`services/text_cleaning.py`) : sinon ils s'affichent comme
des carrés vides.

## 3. Recherche (F2, F3, F9) — `services/retrieval.py`

- **Lexicale** : `search_vector @@ tsquery`, classement `ts_rank_cd`. La requête est analysée en français
  (racinisation, mots vides) **et** en arabe normalisé (`normalize_arabic`, mots vides arabes retirés), les deux
  `tsquery` étant combinées par OU. Deux variantes : *tous les mots* (recherche par mots-clés, syntaxe web :
  guillemets, `OR`, `-mot`) et *au moins un mot* (questions en langage naturel, utilisée par l'hybride).
- **Sémantique** : distance cosinus `<=>` sur l'index HNSW ; `hnsw.iterative_scan = relaxed_order` (pgvector 0.8)
  garantit k résultats même avec des filtres sélectifs. bge-m3 étant multilingue, une question arabe retrouve un
  article français et inversement.
- **Hybride** : 30 candidats lexicaux + 30 sémantiques fusionnés par **Reciprocal Rank Fusion pondérée**
  (k = 60, poids du lexical réglable par `HYBRID_LEXICAL_WEIGHT`), puis **reranking** des 30 meilleurs par un
  cross-encoder multilingue. Si le reranker n'est pas disponible, la recherche continue sans lui.
- **Choix par défaut, fondé sur l'évaluation** : sur le jeu de test, la recherche **sémantique** seule obtient
  les meilleurs résultats (Hit@1 0,93, MRR 0,95) devant l'hybride + reranking (Hit@1 0,83) et l'hybride simple
  (0,43), pour un temps de 0,4 s contre 5,5 s. Raison : une question arabe ne partage aucun mot avec un article
  français, et les questions en langage naturel apportent au lexical des mots peu discriminants. Le RAG et
  l'écran de recherche utilisent donc la recherche sémantique par défaut (`RAG_RETRIEVAL_MODE`) ; les modes
  lexical et hybride restent disponibles et comparés (F9).
- **Filtres de métadonnées** (toutes stratégies) : type, domaine, langue, document, intervalle de dates.
- **Version en vigueur** : une jointure `LATERAL` remplace chaque passage trouvé par la version **en vigueur** de
  son article (`valid_to IS NULL`). Une question peut ainsi correspondre au mieux à l'ancien texte français, la
  réponse s'appuie quand même sur la nouvelle rédaction. Les doublons de versions sont ensuite fusionnés.
- **Abréviations** développées avant la recherche : CDD, CDI, SMIG, SMAG, TVA, IRPP, CNSS, JORT.
- **Qualité de l'index HNSW** : `hnsw.ef_search = 200` (`HNSW_EF_SEARCH`, défaut pgvector 40). Avec 40, après
  plusieurs réindexations, des articles pertinents de la Constitution n'étaient plus retrouvés (Hit@1 0,93 → 0,82) ;
  avec 200 la recherche redonne le résultat exact pour un coût négligeable sur ~3 000 passages. Après chaque
  indexation, `VACUUM (ANALYZE) legal_chunk` élimine les entrées mortes de l'index (`indexing.vacuum_chunks`).

## 4. RAG (F4, F6, F7) — `services/rag.py`

1. Détection de la langue (proportion de lettres arabes) ; la langue de réponse peut être imposée (F6).
   **Question arabe, textes seulement en français** (les codes ; `french_only_sources`) : la réponse est rédigée
   en français, langue du texte, et l'interface l'indique en arabe (`french_only = true`). Rédiger directement en
   arabe à partir du français faisait commettre au modèle 3B des contresens (« الإعدام » pour « emprisonnement à
   vie », « ثلاثة أشهر » pour 30 jours) ; une traduction de la réponse par le même modèle a été essayée puis
   écartée (sur 10 phrases, 4 à 5 seulement sans chiffre changé ni mot étranger, et des contresens non
   détectables). Le modèle reçoit la question arabe **et** sa traduction française (`french_question`, lexique
   arabe -> français des termes juridiques) : avec la seule question arabe il se trompait de source (préavis de
   grève : « un mois » au lieu de 10 jours), avec la seule traduction une traduction imparfaite faussait d'autres
   réponses. En cas de refus, second essai avec la seule question française ; événement de flux `reset` : le
   premier essai affiché est effacé. Les blocs sources que le modèle recopie parfois après sa réponse
   (« [1] Code … – Article 7 … ») sont retirés (`strip_source_echo`).
2. Recherche (sémantique par défaut, cf. § 3), puis **un passage par article** (k = 5 par défaut).
3. **Garde-fou de pertinence** : si la meilleure similarité cosinus est inférieure à `RAG_MIN_SIMILARITY` (0,45),
   le système répond qu'il n'a rien trouvé, **sans appeler le LLM**.
4. Prompt : instructions dans le message *système* ; sources numérotées `[n] Titre – Article (référence)` dans un
   bloc `<sources>` et question dans un bloc `<question>`, déclarés comme données. Les chevrons `<` `>` du contenu
   sont neutralisés pour qu'un passage ne puisse pas fermer son bloc (protection contre l'injection de prompt).
5. Vérification des citations `[n]` : chaque source reçoit `cited = true/false` ; une réponse sans citation valide
   est marquée `supported = false` et signalée dans l'interface.
6. Avertissement « pas un avis juridique » dans la langue de la réponse ; journalisation dans `evaluation_log`.

### 4.1 Réponses à jour et historique

- Chaque source porte sa version : « version en vigueur depuis le 23/05/2025, issue de la Loi n° 2025-9 » ou
  « texte consolidé du code ».
- Les sources issues d'une loi modificative sont marquées « règle en vigueur » (en minuscules : si le modèle
  recopie l'étiquette, la phrase reste naturelle). Elles gardent leur rang de pertinence : les placer d'office en
  tête faisait citer un article récent moins pertinent (préavis → article 6-3 sur la période d'essai). Les règles
  de prompt correspondantes (« Depuis la loi n° … », dispositions transitoires) ne sont ajoutées **que si** une
  telle source est présente : une consigne inutile alourdit le prompt et le modèle 3B oublie alors les renvois.
- **Contrôle des chiffres** (`services/figures.py`) : chaque nombre de la réponse (chiffres ou lettres, FR et AR :
  « six mois », « ستة أشهر », « 10 000 », « dix mille », « شهرين ») doit figurer dans les sources citées ; sinon il
  est renvoyé dans `unverified_figures` et l'interface invite à vérifier l'article. Les renvois, numéros d'articles,
  références de textes et années ne sont pas contrôlés. Exemple réel : « عطلة الولادة ثلاثة أشهر » alors que
  l'article 64 dit 30 jours → « 3 » signalé.
  Une durée d'une unité en lettres (« d'un mois », « une année », « شهر واحد ») compte pour 1 : « Le préavis de
  grève est d'un mois » (le texte dit 10 jours) est ainsi signalé. Un chiffre absent des articles cités mais présent
  dans un autre article trouvé (« 120 dinars » de l'article 264, non cité) rattache cet article à la réponse au lieu
  de déclencher une fausse alerte (sauf 1 et 2, trop courants pour être probants).
- **Traduction indicative** (migration 005, `legal_article.translation_fr`) : les nouvelles rédactions de la loi
  n° 2025-9 n'existent officiellement qu'en arabe. Une traduction française de travail
  (`data/raw/amendments/loi_2025_9_traduction_fr.md`, contrôle automatique des chiffres, dates et durées, puis
  relecture phrase par phrase) est chargée par `07_load_amendment.py` (champ `content_fr` du JSON). Elle est
  indexée comme passages français supplémentaires et, pour une réponse en français, transmise au LLM à la place du
  texte arabe avec la mention « traduction indicative ». L'interface affiche toujours le texte officiel arabe, la
  traduction en dessous, et l'avertissement « seul le texte arabe publié au JORT fait foi ».
- **En-tête des sources** : pour une version récente, seul le texte modificatif est indiqué (« règle en vigueur
  issue de la Loi n° 2025-9 (en vigueur depuis le 23/05/2025) », en arabe « القانون عدد 9 لسنة 2025 ») ; avec la
  référence du code (« Loi n° 66-27 »), le modèle écrivait « depuis la loi n° 66-27 ». Les articles d'une loi
  sont étiquetés « texte de la Loi n° … » (et non « texte consolidé du code ») ; ses dispositions transitoires
  (art. 6 à 10 de la loi n° 2025-9) portent la note « disposition transitoire » et le prompt interdit de s'en
  servir pour énoncer la règle actuelle.
- **Post-traitement de la réponse** : la phrase de refus ajoutée par le modèle *après* une vraie réponse est
  retirée ; si le modèle n'a mis aucun renvoi, une phrase qui reprend presque mot pour mot une source (≥ 8 mots,
  ≥ 60 % de ses trigrammes) est rattachée à cette source (attribution vérifiable, rien n'est ajouté au texte).
- **Ancienne règle** : quand la source citée a une version précédente en base, l'interface affiche sous la réponse
  « Cette règle a changé » et, dépliable, le texte de l'ancienne règle « applicable avant le … », avec un rappel
  des dispositions transitoires possibles. Pas de second appel au LLM (temps de réponse inchangé).
- **Historique d'un article** (`services/history.py`) : texte d'origine du code (seulement si la base contient
  l'ancienne rédaction), mentions « Modifié / Ajouté / Abrogé / Supprimé par la loi n° … du … » en tête d'article
  (références inversées « n° 28-2011 » et dates « 18/04/2011 » comprises), versions successives et
  modifications partielles. Affiché sous chaque source et sur la fiche du code.

### 4.2 Textes récents à vérifier — `services/recent.py`

- **Date de mise à jour d'un code** : date la plus récente des textes cités **n'importe où** dans ses articles
  consolidés (pas seulement en tête : les codes fiscaux indiquent leurs modifications alinéa par alinéa), et au
  moins sa date de promulgation.
- Sont signalés les textes qui **modifient ou abrogent** un code cité dans la réponse (`legal_reference`), publiés
  après cette date et non intégrés comme nouvelles versions. Si le titre vise des articles précis (« article
  445 »), le texte n'est signalé que si l'un de ces articles est parmi les sources.
- Exemples : « jours fériés » → décret-loi n° 2021-11 (article 445) ; « peine pour le vol » → loi n° 14 du
  28/07/2025 modifiant le Code pénal.
- Approche écartée : la similarité entre la question et les titres vectorisés. Sur des questions réelles, elle
  varie de 0,33 à 0,51 sans séparer les textes pertinents des textes hors sujet (« peine pour le vol » → décret
  sur des pénalités de retard à 0,375).

### 4.3 Performance (CPU, sans GPU)

Mesures (i5-13500H, Qwen2.5 3B via Ollama) : recherche 0,1 à 0,3 s ; **lecture du prompt par le modèle
20 à 38 s** (1 000 à 1 400 tokens à ~40 tokens/s) ; rédaction 3 à 28 s (~8 tokens/s) ; rechargement du modèle
après 5 min d'inactivité 5 à 9 s. Le nombre de threads d'Ollama ne change presque rien (32 à 41 tokens/s de 4 à
12 threads) ; la partie fixe du prompt (consignes, ~350 tokens) est déjà réutilisée par Ollama d'une question à
l'autre (cache de préfixe : 3,9 s → 1,1 s).

- **Affichage progressif** (`POST /api/ask/stream`, NDJSON ; `rag.stream_answer`) : `prepare` (recherche) →
  événement `sources` envoyé tout de suite (articles affichés en ~2 s) → événements `token` pendant la rédaction
  → événement `final` avec la réponse vérifiée (renvois, chiffres, textes récents) qui remplace le brouillon.
  `answer_question` (réponse complète, évaluation) suit exactement les mêmes étapes.
- **Mémoire des réponses** (`services/answer_cache.py`) : une question identique (normalisée), avec les mêmes
  options, est servie instantanément (mesuré : 0,2 s au lieu de 16 à 50 s). Deux niveaux : mémoire vive, et
  **table `answer_cache`** (migration 006) qui conserve les réponses **après un redémarrage** du serveur ou du PC.
  La clé contient la question normalisée, les options, le modèle, la version des consignes (`CACHE_VERSION`) et
  une empreinte du corpus indexé : toute modification ou réindexation invalide les réponses, qui sont ensuite
  supprimées de la table ; expiration après 30 jours. Une panne de la table n'empêche jamais de répondre. Chaque
  réponse servie reste journalisée (F8). Le rôle du Text-to-SQL n'a aucun droit sur cette table.
- **Modèle gardé en mémoire** (`keep_alive` 60 min) et **préchargé au démarrage** de l'API.
- **Passages limités à 1 500 caractères** (coupure à une fin de phrase) : ne touche que les articles très longs.
- **Essai écarté** : 4 passages au lieu de 5 (≈ −20 % de texte à lire) dégradait des réponses (préavis en arabe,
  congé annuel) : le nombre de passages reste à 5.

## 5. Text-to-SQL (F5) — `services/text_to_sql.py`, `services/sql_validator.py`

```
Question → LLM (schéma + valeurs réelles + exemples FR/AR) → SQL → Validateur → Exécution READ ONLY → Résultat → Réponse
```

- Le prompt décrit les 3 tables autorisées ; les valeurs de `document_type`, `domain` et `reference_type`, ainsi
  que les titres exacts des textes ayant des articles (avec leur nom arabe en commentaire), sont lus **dans la
  base** à chaque requête, donc toujours exacts. Les conventions de vocabulaire (« lois », « décrets »,
  مرسوم / أمر…) et cinq exemples FR/AR complètent le prompt.
- **Indices déterministes** : une année ou une période détectée dans la question (« en 2016 », « سنة 2016 »,
  « entre 2020 et 2025 ») est rappelée au modèle sous forme d'indice SQL ; sans cela, le modèle 3B traduisait
  « en 2016 » par la date du 1er janvier 2016.
- **Correction ciblée** : malgré l'indice, le modèle 3B écrit parfois `publication_date = '2016-01-01'` pour « en
  2016 ». Si la question cite cette année **sans jour précis**, ce filtre est remplacé par
  `EXTRACT(YEAR FROM publication_date) = 2016` (fonction `repair_year_filter`, testée). La requête corrigée passe
  ensuite par le validateur comme toute autre.
- Génération par `qwen2.5-coder:3b` (variante code de Qwen2.5) à température 0 (requête reproductible),
  formulation de la réponse par `qwen2.5:3b`.
- Le LLM peut répondre `IMPOSSIBLE` (demande de modification, hors schéma) : la demande est alors refusée.
- **Validateur** (première protection) : une seule instruction ; aucun mot-clé de modification ou d'administration
  (INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT, COPY, SET…) hors chaînes ; pas de commentaires ;
  arbre `sqlglot` de type SELECT/UNION sans nœud d'écriture, `SELECT … INTO` ni `FOR UPDATE` ; tables limitées à
  `legal_document`, `legal_article`, `legal_reference` (et CTE) ; fonctions `pg_*`, `lo_*`, `dblink`,
  `current_setting`… interdites ; `LIMIT 200` ajouté si absent.
- **Rôle PostgreSQL** (seconde protection) : `readonly_text_to_sql`, `SELECT` sur les 3 tables seulement,
  `default_transaction_read_only`, `statement_timeout` de 5 s ; la connexion est en plus ouverte en `read_only`.
- **Auto-correction** : si la requête est mal formée ou si son exécution échoue (colonne inexistante…), l'erreur
  est renvoyée au LLM pour une seconde et dernière tentative. Une erreur de syntaxe n'est pas présentée comme une
  attaque : seule la violation d'une règle de sécurité marque la requête « bloquée ».
- Réponse : formulée par le LLM à partir du résultat (sans rien inventer) ; valeur unique formatée directement.

## 6. AI Router — `services/router.py`

1. **Règles** explicables : *agrégation* (combien, nombre, liste, كم, عدد…) **et** *objet du corpus* (lois, décrets,
   textes, articles, القوانين…) → Text-to-SQL ; objet du corpus + filtre de date/type → Text-to-SQL ; aucun objet du
   corpus (« combien de jours de congé ») ou indice de contenu (« que prévoit », « droits », ماذا ينص) → RAG.
2. Cas ambigus : classement par le LLM (sortie JSON).
3. LLM indisponible : RAG par défaut.

La décision (moteur, méthode, raison) est renvoyée à l'interface.

## 7. API REST

| Méthode | Chemin | Description |
|---|---|---|
| GET | `/health` | État de la base, nombre de passages indexés, état d'Ollama |
| POST | `/api/ask` | Question → routeur → RAG ou Text-to-SQL (`engine`: auto / rag / text_to_sql) |
| POST | `/api/ask/stream` | Même chose en affichage progressif (NDJSON : `route`, `sources`, `token`…, `final`) |
| POST | `/api/rag`, `/api/sql` | Un moteur précis |
| POST | `/api/route` | Décision du routeur seule |
| GET | `/api/search` | Recherche de passages (`mode`: lexical / semantic / hybrid, filtres) |
| GET | `/api/documents` | Liste filtrée (titre/référence, type, domaine, langue, années, texte intégral) |
| GET | `/api/documents/{id}` | Document, articles (filtre par numéro), liens entrants et sortants |
| GET | `/api/articles/{id}` | Article complet (accès au passage cité, F7) |
| GET | `/api/facets` | Valeurs et effectifs pour les filtres |
| GET | `/api/admin/stats` | État du corpus, de l'indexation, des modèles, statistiques par moteur |
| GET | `/api/admin/logs` | Journal des requêtes (filtre moteur, erreurs seules) |
| POST | `/api/admin/documents` | Import d'un document et de ses articles (F1), indexation en arrière-plan |
| DELETE | `/api/admin/documents/{id}` | Suppression d'un document (et de ses articles et passages) |
| POST/GET | `/api/admin/index` | Lancement / suivi de l'indexation |
| POST | `/api/auth/login` | Connexion administrateur → jeton de session signé (HMAC, `SESSION_HOURS`) |
| GET | `/api/auth/me` | Compte connecté |
| GET/POST | `/api/admin/users` | Liste / création des administrateurs |
| PATCH | `/api/admin/users/{id}` | Activation, désactivation, nouveau mot de passe |

Les endpoints `/api/admin/*` exigent l'en-tête `Authorization: Bearer <jeton>` obtenu par `/api/auth/login`
(mot de passe vérifié sur son empreinte PBKDF2-SHA256 salée de la table `app_user`). Documentation interactive :
`/docs`.

## 8. Configuration — `infra/.env`

| Variable | Défaut | Rôle |
|---|---|---|
| `POSTGRES_*` | | Connexion PostgreSQL |
| `READONLY_PASSWORD` | généré | Mot de passe du rôle en lecture seule |
| `SECRET_KEY` | généré | Clé de signature des sessions administrateur |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | `admin` / généré | Premier compte administrateur (créé par `00_setup_database.py`) |
| `SESSION_HOURS` | `8` | Durée d'une session administrateur |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Serveur Ollama (« localhost » est converti en 127.0.0.1 : sous Windows, la tentative IPv6 coûtait ~2 s par connexion) |
| `LLM_MODEL` | `qwen2.5:3b` | Modèle de rédaction des réponses (ex. `qwen2.5:7b` sur une machine plus puissante) |
| `SQL_LLM_MODEL` | `qwen2.5-coder:3b` | Modèle de génération SQL (variante « coder » de Qwen2.5) |
| `LLM_TIMEOUT_S` | 900 | Délai maximal d'une réponse du LLM (CPU sans GPU) |
| `LLM_TEMPERATURE` | 0.0 | Température de rédaction : 0 = même question, même réponse (le SQL est toujours généré à 0) |
| `EMBEDDING_MODEL` | `BAAI/bge-m3` | Modèle d'embedding (la dimension doit correspondre à `VECTOR(n)`) |
| `RERANKER_MODEL` | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` | Cross-encoder ; vide = sans reranking |
| `RAG_TOP_K` | 5 | Nombre de sources transmises au LLM |
| `RAG_RETRIEVAL_MODE` | `semantic` | Stratégie de recherche du RAG (`semantic`, `hybrid`, `lexical`) |
| `HNSW_EF_SEARCH` | `200` | Largeur d'exploration de l'index vectoriel HNSW (pgvector `hnsw.ef_search`) |
| `LLM_KEEP_ALIVE` | `60m` | Durée pendant laquelle Ollama garde le modèle en mémoire |
| `ANSWER_CACHE_SIZE` / `ANSWER_CACHE_HOURS` | `256` / `720` | Mémoire des réponses : entrées en mémoire vive / durée de conservation (30 jours, aussi en base) |
| `RAG_SOURCE_MAX_CHARS` | `1500` | Longueur maximale d'un passage transmis au LLM |
| `HYBRID_LEXICAL_WEIGHT` | 1.0 | Poids du classement lexical dans la fusion hybride (sémantique = 1) |
| `RAG_MIN_SIMILARITY` | 0.45 | Seuil de pertinence en dessous duquel le RAG ne répond pas |
| `SQL_STATEMENT_TIMEOUT_MS`, `SQL_MAX_ROWS` | 5000, 200 | Limites du Text-to-SQL |

## 9. Choix et justifications

- **bge-m3** plutôt que multilingual-e5 : meilleure qualité sur l'arabe et recherche multilingue (une question
  arabe retrouve un article français). Dimension 1024 : migration `001_embedding_bge_m3.sql`.
- **Qwen2.5** parmi les candidats (Llama 3.1, Mistral, Qwen2.5) : le plus à l'aise en arabe. Deux variantes de
  taille 3B, pour un temps de réponse acceptable sur CPU sans GPU (section 15.5) : `qwen2.5:3b` rédige les réponses,
  `qwen2.5-coder:3b` (même famille, spécialisée en code) génère le SQL — le modèle généraliste produisait des
  requêtes incohérentes lors des tests. Les deux se changent dans `.env`.
- **Cross-encoder mMARCO multilingue** pour le reranking : ~470 Mo, rapide sur CPU, entraîné en français et en arabe.
- **Constitution arabe depuis Wikisource** : le PDF arabe officiel du JORT est une image scannée (pas de texte
  exploitable sans OCR) ; la transcription Wikisource reproduit le texte publié au JORT, cité comme référence
  officielle. La révision utilisée est figée pour la reproductibilité.
- **Métadonnées seules pour les lois et décrets** : leur texte intégral n'existe qu'en PDF ; leurs métadonnées
  suffisent au Text-to-SQL et à la recherche classique, et le schéma accepte l'ajout ultérieur de leurs articles
  sans modification (scalabilité, section 10).

## 10. Limites connues

- Les codes ne sont disponibles qu'en français (les pages arabes de lois.tn sont exclues par son robots.txt) :
  une question en arabe sur un code reçoit une réponse en français, signalée en arabe.
- Les nouvelles rédactions de la loi n° 2025-9 n'existent officiellement qu'en arabe : la réponse en français
  s'appuie sur une traduction indicative (non officielle), signalée comme telle.
- Les textes signalés « non intégrés » (ex. décret-loi n° 2021-11 sur les jours fériés, loi n° 14 de 2025 sur le
  Code pénal) ne sont présents que par leurs métadonnées : la réponse peut citer l'ancienne règle, l'interface
  avertit l'utilisateur.

- lois.tn publie certains articles à sous-numéro du Code du travail sous un seul numéro (ex. seul l'article 6-4
  apparaît pour la série 6 à 6-4) : seuls les articles publiés par la source sont en base.
- Le domaine des lois et décrets dépend du classement de lois.tn ; une partie des textes n'a pas de domaine.
- Le temps de réponse du RAG dépend du matériel : sur CPU, la génération par le LLM domine (plusieurs dizaines de
  secondes avec un modèle 3B) ; la recherche elle-même prend moins d'une seconde.
- La racinisation n'existe pas pour l'arabe dans PostgreSQL : la recherche lexicale arabe repose sur la
  normalisation ; la recherche sémantique compense.
