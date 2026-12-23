-- ============================================================
-- Schéma de la base de données -- projet BDA (Master Pro GL)
-- Conforme au modèle conceptuel du cahier des charges (section 8)
-- ============================================================

-- Extension pour la recherche vectorielle (RAG / recherche sémantique)
CREATE EXTENSION IF NOT EXISTS vector;

-- ------------------------------------------------------------
-- legal_document : un texte de loi dans son ensemble
-- (ex : "Code du travail", "Loi n°66-27")
-- ------------------------------------------------------------
CREATE TABLE legal_document (
    id SERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    document_type TEXT NOT NULL,       -- 'constitution', 'code', 'loi', 'decret', 'arrete'
    reference_number TEXT,             -- ex : "Loi n°66-27"
    publication_date DATE,
    language TEXT NOT NULL CHECK (language IN ('fr', 'ar')),
    domain TEXT,                       -- ex : "travail", "commerce", "obligations"
    source_url TEXT,
    title_embedding VECTOR(1024),      -- titre vectorisé (bge-m3), réservé à la recherche par titre
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------
-- legal_article : un article à l'intérieur d'un document, avec ses
-- versions successives (données temporelles) : période de validité
-- [valid_from, valid_to) ; valid_to IS NULL = version en vigueur ;
-- valid_from NULL = version consolidée d'origine (date inconnue).
-- ------------------------------------------------------------
CREATE TABLE legal_article (
    id SERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES legal_document(id) ON DELETE CASCADE,
    article_number TEXT NOT NULL,      -- ex : "Article 14"
    content TEXT NOT NULL,
    language TEXT CHECK (language IN ('fr', 'ar')),   -- si différente de celle du document
    valid_from DATE,
    valid_to DATE,
    amended_by_document_id INTEGER REFERENCES legal_document(id) ON DELETE SET NULL,  -- texte ayant introduit cette version
    previous_version_id INTEGER REFERENCES legal_article(id) ON DELETE SET NULL,
    note TEXT,                         -- modification partielle signalée
    translation_fr TEXT,               -- traduction française indicative (non officielle) d'un article en arabe
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_legal_article_validity CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);

-- ------------------------------------------------------------
-- legal_chunk : un morceau de texte indexé pour la recherche
-- (un article peut être découpé en plusieurs chunks s'il est long)
-- ------------------------------------------------------------
CREATE TABLE legal_chunk (
    id SERIAL PRIMARY KEY,
    article_id INTEGER NOT NULL REFERENCES legal_article(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('fr', 'ar')),
    embedding VECTOR(1024),            -- dimension du modèle BAAI/bge-m3 (cf. settings.embedding_dim)
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Recherche sémantique (pgvector, index HNSW -- distance cosinus)
CREATE INDEX idx_legal_chunk_embedding
    ON legal_chunk USING hnsw (embedding vector_cosine_ops);

-- Normalisation de l'arabe pour la recherche lexicale : suppression
-- des voyelles brèves (tashkil) et de la tatweel, unification des
-- formes de alif / ya / ta marbouta (« الدّستور » = « الدستور »).
CREATE OR REPLACE FUNCTION normalize_arabic(input TEXT)
RETURNS TEXT
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
RETURNS NULL ON NULL INPUT
AS $$
    SELECT translate(
        regexp_replace(input, '[ً-ْٰـ]', '', 'g'),
        'أإآٱىة',
        'اااايه'
    );
$$;

-- Recherche lexicale (F2 / F9) -- colonne générée + index GIN.
-- Configuration choisie selon la langue du chunk : 'french'
-- (racinisation) ou 'simple' + normalisation pour l'arabe.
ALTER TABLE legal_chunk
    ADD COLUMN search_vector tsvector
    GENERATED ALWAYS AS (
        CASE WHEN language = 'ar'
             THEN to_tsvector('simple'::regconfig, normalize_arabic(content))
             ELSE to_tsvector('french'::regconfig, content)
        END
    ) STORED;

CREATE INDEX idx_legal_chunk_search_vector
    ON legal_chunk USING gin (search_vector);

-- ------------------------------------------------------------
-- legal_reference : relation entre deux documents
-- (ex : un décret d'application qui référence une loi)
-- ------------------------------------------------------------
CREATE TABLE legal_reference (
    id SERIAL PRIMARY KEY,
    source_document_id INTEGER NOT NULL REFERENCES legal_document(id) ON DELETE CASCADE,
    target_document_id INTEGER NOT NULL REFERENCES legal_document(id) ON DELETE CASCADE,
    reference_type TEXT NOT NULL        -- "modifie", "abroge", "application_de", "cite", "traduction_de"
);

-- ------------------------------------------------------------
-- evaluation_log : trace chaque requête pour le protocole
-- d'évaluation (F8 du cahier des charges)
-- ------------------------------------------------------------
CREATE TABLE evaluation_log (
    id SERIAL PRIMARY KEY,
    question TEXT NOT NULL,
    question_language TEXT NOT NULL CHECK (question_language IN ('fr', 'ar')),
    engine_used TEXT NOT NULL CHECK (engine_used IN ('rag', 'text_to_sql', 'hybrid')),
    retrieved_chunk_ids INTEGER[],       -- chunks utilisés par le RAG, le cas échéant
    generated_sql TEXT,                  -- requête SQL générée, le cas échéant
    sql_result JSONB,
    final_answer TEXT,
    response_time_ms INTEGER,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------
-- Index utiles pour les requêtes analytiques (Text-to-SQL, F5)
-- ------------------------------------------------------------
CREATE INDEX idx_legal_document_type ON legal_document(document_type);
CREATE INDEX idx_legal_document_domain ON legal_document(domain);
CREATE INDEX idx_legal_document_date ON legal_document(publication_date);
CREATE INDEX idx_legal_document_language ON legal_document(language);
CREATE INDEX idx_legal_article_document ON legal_article(document_id);
CREATE INDEX idx_legal_article_current ON legal_article(document_id) WHERE valid_to IS NULL;
CREATE INDEX idx_legal_document_title_embedding ON legal_document USING hnsw (title_embedding vector_cosine_ops);
CREATE INDEX idx_legal_chunk_article ON legal_chunk(article_id);

-- ------------------------------------------------------------
-- Unicité : les scripts de chargement peuvent être relancés
-- sans créer de doublons
-- ------------------------------------------------------------
CREATE UNIQUE INDEX uq_legal_document_source_url ON legal_document(source_url);
CREATE UNIQUE INDEX uq_legal_reference
    ON legal_reference(source_document_id, target_document_id, reference_type);

-- ------------------------------------------------------------
-- app_user : comptes administrateurs (section 5.2 : gestion des
-- utilisateurs). Mot de passe stocké sous forme d'empreinte
-- PBKDF2-SHA256 salée, jamais en clair.
-- ------------------------------------------------------------
CREATE TABLE app_user (
    id SERIAL PRIMARY KEY,
    username TEXT NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9._-]{3,40}$'),
    full_name TEXT,
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ
);

-- ------------------------------------------------------------
-- answer_cache : mémoire permanente des réponses (performance).
-- Une question identique est resservie en ~1 s, même après un
-- redémarrage ; clé = empreinte de la question normalisée, des
-- options, du modèle et de l'état du corpus (corpus_state).
-- ------------------------------------------------------------
CREATE TABLE answer_cache (
    cache_key    TEXT PRIMARY KEY,
    question     TEXT NOT NULL,
    corpus_state TEXT NOT NULL,
    result       JSONB NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    hits         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX answer_cache_created_idx ON answer_cache (created_at);

-- ------------------------------------------------------------
-- Suivi des migrations (app/db/migrations) : une base créée
-- avec ce fichier est déjà à jour.
-- ------------------------------------------------------------
CREATE TABLE schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO schema_migrations (version) VALUES
    ('001_embedding_bge_m3'),
    ('002_bilingue_et_unicite'),
    ('003_comptes_administrateurs'),
    ('004_versions_articles'),
    ('005_traduction_articles'),
    ('006_memoire_reponses');

-- ------------------------------------------------------------
-- Rôle en lecture seule du module Text-to-SQL (section 11) :
-- créé par scripts/00_setup_database.py, avec le mot de passe
-- de infra/.env (jamais écrit dans le dépôt). Il n'a accès qu'en
-- SELECT aux tables utiles : legal_document, legal_article,
-- legal_reference (ni les embeddings, ni les journaux).
-- ------------------------------------------------------------
