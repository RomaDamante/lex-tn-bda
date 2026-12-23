# Dictionnaire des données

Base PostgreSQL 15 `projet_juridique`, extension **pgvector 0.8**. Le schéma complet est dans
[`backend/app/db/schema.sql`](../backend/app/db/schema.sql) ; les évolutions d'une base existante sont dans
[`backend/app/db/migrations/`](../backend/app/db/migrations/).

Il est conforme au modèle conceptuel du cahier des charges (section 8, figure 2) : une seule base sert à la fois de
**base relationnelle** (métadonnées, Text-to-SQL), de **moteur de recherche lexicale** (`tsvector`) et de **base
vectorielle** (`pgvector`).

```
legal_document 1 ──── n legal_article 1 ──── n legal_chunk
      │ 1                                          (embedding VECTOR(1024), search_vector TSVECTOR)
      ├── n legal_reference (source) ──┐
      └── n legal_reference (cible)  ──┘
legal_article ── previous_version_id ──> legal_article   (versions successives d'un article)
legal_article ── amended_by_document_id ──> legal_document (loi qui a introduit la version)
evaluation_log (journal des requêtes, F8)   app_user (administrateurs)   schema_migrations (versions du schéma)
```

## legal_document — un texte juridique

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | SERIAL | PK | Identifiant |
| `title` | TEXT | NOT NULL | Titre officiel (« Loi n° 2019-15 du 13 février 2019 portant loi organique du budget ») |
| `document_type` | TEXT | NOT NULL, indexé | Type de texte (voir valeurs ci-dessous) |
| `reference_number` | TEXT | | Référence officielle : « Loi n° 66-27 », « Décret gouvernemental n° 2016-1 », « Constitution 2022 » |
| `publication_date` | DATE | indexé | Date du texte |
| `language` | TEXT | NOT NULL, CHECK `fr`/`ar`, indexé | Langue du document |
| `domain` | TEXT | indexé | Domaine juridique (NULL = non classé par la source) |
| `source_url` | TEXT | UNIQUE | Adresse de la source ; sert d'identifiant stable pour recharger un document sans doublon |
| `title_embedding` | VECTOR(1024) | index **HNSW** | Titre vectorisé (`BAAI/bge-m3`, `scripts/08_embed_titles.py`). Non lisible par le rôle du Text-to-SQL. Essayé pour signaler les textes récents liés à une question, puis écarté (similarités trop bruitées, voir `documentation_technique.md` § 4.2) ; conservé pour une future recherche par titre |
| `created_at` | TIMESTAMPTZ | NOT NULL, défaut `now()` | Date d'insertion |

**Valeurs de `document_type`** : `constitution`, `code`, `loi`, `loi_organique`, `decret_loi`, `decret`,
`decret_gouvernemental`, `decret_presidentiel` (et `arrete` si collecté).
Correspondance arabe (terminologie tunisienne) : قانون = loi, قانون أساسي = loi organique, مرسوم = décret-loi,
أمر = décret, مجلة = code.

**Valeurs de `domain`** : `constitutionnel`, `social` (travail, emploi, sécurité sociale), `fiscal`, `penal`, `douane`,
`transport`, `banque`, `investissement`, `foncier`, `sante`, `assurance`, `collectivites_locales`,
`finances_publiques`, `marche_financier`, `microfinance`, `energie`. Pour les lois et décrets, le domaine provient
des catégories de lois.tn ; pour les codes, il est fixé dans `01_scrape_codes.py`.

## legal_article — un article d'un texte

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | SERIAL | PK | Identifiant |
| `document_id` | INTEGER | FK → `legal_document.id` ON DELETE CASCADE, indexé | Texte auquel appartient l'article |
| `article_number` | TEXT | NOT NULL | « Article 14 », « Article 14 bis », « Article 6-4 », « Article 9 (abrogé) », « الفصل 89 » |
| `content` | TEXT | NOT NULL | Texte de l'article (un paragraphe par ligne) |
| `language` | TEXT | CHECK `fr`/`ar` | Langue de l'article quand elle diffère de celle du document (ex. nouvelle rédaction en arabe d'un article du Code du travail en français) ; NULL = langue du document |
| `valid_from` | DATE | | Entrée en vigueur de cette version ; NULL = version consolidée d'origine (date non connue) |
| `valid_to` | DATE | index partiel `WHERE valid_to IS NULL` | Fin de validité (exclue) ; **NULL = version en vigueur** |
| `amended_by_document_id` | INTEGER | FK → `legal_document.id` ON DELETE SET NULL | Texte qui a introduit cette version (ex. loi n° 2025-9) |
| `previous_version_id` | INTEGER | FK → `legal_article.id` ON DELETE SET NULL | Version remplacée |
| `note` | TEXT | | Modification partielle signalée sans nouvelle rédaction complète (ex. un alinéa modifié) |
| `translation_fr` | TEXT | | Traduction française **indicative, non officielle** d'un article dont le texte officiel est en arabe (ex. loi n° 2025-9). Affichée avec la mention « seul le texte arabe publié au JORT fait foi », indexée comme passages français (`metadata.translation = true`) et transmise au LLM pour une réponse en français |
| `created_at` | TIMESTAMPTZ | NOT NULL | Date d'insertion |

Contrainte `chk_legal_article_validity` : `valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from`.
Une seule version en vigueur par (`document_id`, `article_number`) (vérifié par les tests). L'intervalle de validité
est `[valid_from, valid_to)` : une version remplacée le 23/05/2025 a `valid_to = 2025-05-23` et la nouvelle
`valid_from = 2025-05-23`. Les versions sont créées par `scripts/07_load_amendment.py`.

Seuls les **codes** et la **Constitution** (FR et AR) ont leurs articles en base : ce sont les textes interrogés par
le RAG. Les lois et décrets sont présents par leurs **métadonnées** (Text-to-SQL). Les articles abrogés sont
conservés (traçabilité) mais ne sont pas indexés pour la recherche.

## legal_chunk — passage indexé pour la recherche

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | SERIAL | PK | Identifiant |
| `article_id` | INTEGER | FK → `legal_article.id` ON DELETE CASCADE, indexé | Article d'origine |
| `content` | TEXT | NOT NULL | Texte du passage (≤ 1 000 caractères, chevauchement de 150) |
| `language` | TEXT | NOT NULL, CHECK `fr`/`ar` | Langue du passage |
| `embedding` | VECTOR(1024) | index **HNSW** (`vector_cosine_ops`) | Vecteur `BAAI/bge-m3` normalisé, calculé sur « *document* - *article* : *passage* » |
| `search_vector` | TSVECTOR | colonne générée, index **GIN** | `to_tsvector('french', content)` pour le français ; `to_tsvector('simple', normalize_arabic(content))` pour l'arabe |
| `metadata` | JSONB | | `document_id`, `document_title`, `article_number`, `chunk_index`, `chunk_count`, `source_url`, `embedding_model` ; `translation: true` pour un passage de traduction indicative (la recherche présente alors le texte officiel de l'article) |
| `created_at` | TIMESTAMPTZ | NOT NULL | Date d'insertion |

La fonction SQL **`normalize_arabic(text)`** (IMMUTABLE) supprime les voyelles brèves (tashkil) et la tatweel, et
unifie أ/إ/آ/ٱ → ا, ى → ي, ة → ه : « الدّستور » et « الدستور » produisent le même lexème.

## legal_reference — lien entre deux textes

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | SERIAL | PK | Identifiant |
| `source_document_id` | INTEGER | FK → `legal_document.id` ON DELETE CASCADE | Texte qui agit (modifie, abroge, applique, cite, promulgue, traduit) |
| `target_document_id` | INTEGER | FK → `legal_document.id` ON DELETE CASCADE | Texte visé |
| `reference_type` | TEXT | NOT NULL | `modifie`, `abroge`, `application_de`, `cite`, `promulgue`, `traduction_de` |

Unicité sur (`source_document_id`, `target_document_id`, `reference_type`). Les liens sont extraits
automatiquement par `scripts/05_extract_references.py` (mentions « modifié par la loi n° … » dans les articles,
verbes des titres de lois et décrets, texte de promulgation des codes, versions FR/AR de la Constitution).

## evaluation_log — journal des requêtes (F8, traçabilité section 11)

| Colonne | Type | Description |
|---|---|---|
| `id` | SERIAL | Identifiant |
| `question` | TEXT | Question posée |
| `question_language` | TEXT (`fr`/`ar`) | Langue détectée |
| `engine_used` | TEXT (`rag`/`text_to_sql`/`hybrid`) | Moteur choisi par le routeur |
| `retrieved_chunk_ids` | INTEGER[] | Passages transmis au LLM (RAG) |
| `generated_sql` | TEXT | Requête SQL générée (Text-to-SQL) |
| `sql_result` | JSONB | Colonnes, 50 premières lignes, nombre de lignes |
| `final_answer` | TEXT | Réponse affichée |
| `response_time_ms` | INTEGER | Temps de réponse total |
| `error` | TEXT | Erreur éventuelle ; « BLOQUÉ : … » pour une requête refusée par la sécurité |
| `created_at` | TIMESTAMPTZ | Horodatage |

## app_user — comptes administrateurs (section 5.2)

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | SERIAL | PK | Identifiant |
| `username` | TEXT | NOT NULL, UNIQUE, CHECK `^[a-z0-9._-]{3,40}$` | Identifiant de connexion |
| `full_name` | TEXT | | Nom affiché |
| `password_hash` | TEXT | NOT NULL | Empreinte PBKDF2-SHA256 salée (jamais le mot de passe en clair) |
| `is_active` | BOOLEAN | NOT NULL, défaut `true` | Compte désactivé = connexion refusée |
| `created_at` | TIMESTAMPTZ | NOT NULL | Date de création |
| `last_login_at` | TIMESTAMPTZ | | Dernière connexion |

## answer_cache — mémoire permanente des réponses (migration 006, performance)

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `cache_key` | TEXT | PK | Empreinte SHA-256 de la clé (question normalisée, options, modèle, version des consignes, état du corpus) |
| `question` | TEXT | NOT NULL | Question normalisée (lisibilité) |
| `corpus_state` | TEXT | NOT NULL | Empreinte du corpus au moment de la réponse ; les lignes d'un ancien état sont supprimées |
| `result` | JSONB | NOT NULL | Réponse complète renvoyée par l'API |
| `created_at` | TIMESTAMPTZ | NOT NULL, défaut `now()` | Date de la réponse (expiration après `ANSWER_CACHE_HOURS`, 30 jours) |
| `hits` | INTEGER | NOT NULL, défaut 0 | Nombre de fois où la réponse a été resservie |

Index : `answer_cache_created_idx (created_at)`. Aucun droit pour le rôle du Text-to-SQL.

## schema_migrations

| Colonne | Type | Description |
|---|---|---|
| `version` | TEXT PK | Nom du fichier de migration appliqué |
| `applied_at` | TIMESTAMPTZ | Date d'application |

## Rôles et droits

| Rôle | Utilisé par | Droits |
|---|---|---|
| `postgres` (ou `POSTGRES_USER`) | API, scripts de chargement | Tous droits sur la base |
| `readonly_text_to_sql` | Exécution des requêtes du Text-to-SQL | `SELECT` sur `legal_document` (sauf `title_embedding`), `legal_article`, `legal_reference` **uniquement** (droits par colonne) ; `default_transaction_read_only = on` ; `statement_timeout = 5 s` ; aucun accès à `legal_chunk`, `evaluation_log`, `app_user` ni au catalogue applicatif |

## Index

| Index | Table | Type | Usage |
|---|---|---|---|
| `idx_legal_chunk_embedding` | legal_chunk(embedding) | HNSW, cosinus | Recherche sémantique (F3) |
| `idx_legal_chunk_search_vector` | legal_chunk(search_vector) | GIN | Recherche lexicale (F2, F9) |
| `idx_legal_document_type` / `_domain` / `_date` / `_language` | legal_document | B-tree | Filtres et requêtes analytiques (F5) |
| `uq_legal_document_source_url` | legal_document(source_url) | B-tree unique | Chargement idempotent |
| `uq_legal_reference` | legal_reference | B-tree unique | Pas de lien en double |
| `idx_legal_article_document`, `idx_legal_chunk_article` | clés étrangères | B-tree | Jointures |
| `idx_legal_article_current` | legal_article(document_id) `WHERE valid_to IS NULL` | B-tree partiel | Versions en vigueur (recherche, comptages) |
| `idx_legal_document_title_embedding` | legal_document(title_embedding) | HNSW, cosinus | Recherche par titre (réservé) |
