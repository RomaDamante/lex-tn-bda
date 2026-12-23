-- ============================================================
-- Migration 005 -- traduction indicative des articles
--
-- Certaines nouvelles rédactions n'existent officiellement qu'en
-- arabe (ex. loi n° 2025-9 publiée au JORT). translation_fr contient
-- une traduction française de travail, NON officielle, affichée avec
-- la mention « seul le texte arabe publié au JORT fait foi ».
-- Elle est aussi indexée (passages marqués metadata.translation) pour
-- qu'une question en français retrouve l'article, et transmise au LLM
-- pour une réponse en français.
-- Le rôle du Text-to-SQL reçoit ses droits par colonne dans
-- scripts/00_setup_database.py (à relancer après cette migration).
-- ============================================================

BEGIN;

ALTER TABLE legal_article ADD COLUMN IF NOT EXISTS translation_fr TEXT;

COMMIT;
