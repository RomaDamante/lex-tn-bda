-- ============================================================
-- Migration 004 -- versions des articles (données temporelles)
--
-- Une loi récente peut remplacer un article d'un code : l'ancienne
-- version est conservée (historique) et la nouvelle devient la
-- version en vigueur. Période de validité [valid_from, valid_to) :
--   valid_to IS NULL  -> version en vigueur ;
--   valid_from NULL   -> version consolidée d'origine (date inconnue).
--
-- + language : langue de l'article quand elle diffère de celle du
--   document (ex. nouvelle version officielle en arabe d'un article
--   d'un code chargé en français).
-- + note : modification partielle signalée sans nouvelle version.
-- + title_embedding : vecteur du titre des textes, pour retrouver les
--   lois et décrets récents liés à une question (« textes récents »).
-- ============================================================

BEGIN;

ALTER TABLE legal_article
    ADD COLUMN IF NOT EXISTS language TEXT CHECK (language IN ('fr', 'ar')),
    ADD COLUMN IF NOT EXISTS valid_from DATE,
    ADD COLUMN IF NOT EXISTS valid_to DATE,
    ADD COLUMN IF NOT EXISTS amended_by_document_id INTEGER REFERENCES legal_document(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS previous_version_id INTEGER REFERENCES legal_article(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS note TEXT;

ALTER TABLE legal_article DROP CONSTRAINT IF EXISTS chk_legal_article_validity;
ALTER TABLE legal_article ADD CONSTRAINT chk_legal_article_validity
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from);

-- Versions en vigueur (filtre utilisé par toutes les recherches)
CREATE INDEX IF NOT EXISTS idx_legal_article_current ON legal_article (document_id) WHERE valid_to IS NULL;

ALTER TABLE legal_document ADD COLUMN IF NOT EXISTS title_embedding VECTOR(1024);
CREATE INDEX IF NOT EXISTS idx_legal_document_title_embedding
    ON legal_document USING hnsw (title_embedding vector_cosine_ops);

COMMIT;
