-- ============================================================
-- Migration 003 -- comptes administrateurs (section 5.2 du
-- cahier des charges : « l'administrateur peut gérer les
-- utilisateurs »).
--
-- Les mots de passe ne sont jamais stockés en clair : seulement
-- une empreinte PBKDF2-SHA256 salée (app/services/auth.py).
-- Le rôle en lecture seule du Text-to-SQL n'a AUCUN droit sur
-- cette table (droits accordés table par table).
-- ============================================================

BEGIN;

CREATE TABLE IF NOT EXISTS app_user (
    id SERIAL PRIMARY KEY,
    username TEXT NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9._-]{3,40}$'),
    full_name TEXT,
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ
);

COMMIT;
