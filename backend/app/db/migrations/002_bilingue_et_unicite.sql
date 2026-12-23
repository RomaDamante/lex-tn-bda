-- ============================================================
-- Migration 002 -- recherche lexicale bilingue + unicité
--
-- 1. normalize_arabic() : supprime les voyelles brèves (tashkil),
--    la tatweel et unifie les formes de alif / ya / ta marbouta,
--    pour qu'une recherche « الدستور » trouve « الدّستور ».
-- 2. search_vector choisit la configuration selon la langue du
--    chunk : 'french' (racinisation) ou 'simple' + normalisation
--    pour l'arabe (PostgreSQL n'a pas de racinisation arabe).
-- 3. Unicité de legal_document.source_url et de legal_reference
--    pour que les chargements puissent être relancés sans doublons.
-- ============================================================

BEGIN;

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

DROP INDEX IF EXISTS idx_legal_chunk_search_vector;
ALTER TABLE legal_chunk DROP COLUMN IF EXISTS search_vector;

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

CREATE UNIQUE INDEX IF NOT EXISTS uq_legal_document_source_url
    ON legal_document (source_url);

CREATE UNIQUE INDEX IF NOT EXISTS uq_legal_reference
    ON legal_reference (source_document_id, target_document_id, reference_type);

CREATE INDEX IF NOT EXISTS idx_legal_article_document ON legal_article (document_id);
CREATE INDEX IF NOT EXISTS idx_legal_chunk_article ON legal_chunk (article_id);
CREATE INDEX IF NOT EXISTS idx_legal_document_language ON legal_document (language);

COMMIT;
