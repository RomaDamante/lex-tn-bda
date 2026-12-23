-- ============================================================
-- Migration 006 -- mémoire permanente des réponses (performance)
--
-- Sur CPU, une réponse du RAG prend 15 à 60 s. Les réponses déjà
-- données sont conservées ici : une question identique est servie en
-- ~1 s, même après un redémarrage du serveur (la mémoire en RAM, elle,
-- était perdue). La clé (empreinte SHA-256) tient compte de la question
-- normalisée, des options, du modèle, de la version des consignes et de
-- l'état du corpus (corpus_state) : dès que le corpus change, les
-- anciennes réponses ne sont plus utilisées, puis sont supprimées.
-- Le rôle du Text-to-SQL n'a aucun droit sur cette table.
-- ============================================================

BEGIN;

CREATE TABLE IF NOT EXISTS answer_cache (
    cache_key    TEXT PRIMARY KEY,                 -- SHA-256 de la clé complète
    question     TEXT NOT NULL,                    -- lisibilité (administration)
    corpus_state TEXT NOT NULL,                    -- empreinte du corpus au moment de la réponse
    result       JSONB NOT NULL,                   -- réponse complète renvoyée par l'API
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    hits         INTEGER NOT NULL DEFAULT 0        -- nombre de fois où la réponse a été resservie
);

CREATE INDEX IF NOT EXISTS answer_cache_created_idx ON answer_cache (created_at);

COMMIT;
