-- ============================================================
-- Migration 001 -- passage des embeddings à 1024 dimensions
-- Modèle retenu : BAAI/bge-m3 (candidat du cahier des charges,
-- section 9), meilleur en arabe que les modèles 384 dimensions.
-- À appliquer une seule fois sur une base créée avec l'ancien
-- schema.sql (VECTOR(384)). La table legal_chunk doit être vide
-- ou sera vidée (les anciens vecteurs ne sont pas convertibles).
-- ============================================================

BEGIN;

TRUNCATE legal_chunk;

DROP INDEX IF EXISTS idx_legal_chunk_embedding;

ALTER TABLE legal_chunk ALTER COLUMN embedding TYPE VECTOR(1024);

CREATE INDEX idx_legal_chunk_embedding
    ON legal_chunk USING hnsw (embedding vector_cosine_ops);

COMMIT;
