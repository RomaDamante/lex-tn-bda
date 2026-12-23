"""
Prépare la base PostgreSQL du projet (à lancer avant tout le reste,
et à relancer sans risque après une mise à jour du code).

1. Crée la base si elle n'existe pas.
2. Base vide : applique schema.sql (schéma complet et à jour).
   Base existante : applique les migrations de app/db/migrations
   qui ne l'ont pas encore été (table schema_migrations).
3. Crée / met à jour le rôle en lecture seule du Text-to-SQL
   (section 11 du cahier des charges) :
     - SELECT uniquement sur legal_document, legal_article,
       legal_reference (pas d'accès aux embeddings ni aux journaux) ;
     - transactions en lecture seule par défaut ;
     - délai maximal par requête (statement_timeout).
   Si READONLY_PASSWORD n'est pas défini dans infra/.env, il est
   généré aléatoirement et ajouté au fichier.
4. Comptes administrateurs (section 5.2) : génère SECRET_KEY (signature
   des sessions) et, si aucun compte n'existe, crée le premier compte
   ADMIN_USERNAME (« admin » par défaut) avec ADMIN_PASSWORD (généré et
   ajouté à infra/.env s'il est absent).

Usage :
    python scripts/00_setup_database.py
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

import psycopg
from psycopg import sql

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
from app.core.config import ENV_FILE, settings  # noqa: E402

SCHEMA_FILE = BACKEND_DIR / "app" / "db" / "schema.sql"
MIGRATIONS_DIR = BACKEND_DIR / "app" / "db" / "migrations"
READONLY_TABLES = ["legal_document", "legal_article", "legal_reference"]
HIDDEN_COLUMNS = {"title_embedding"}  # jamais lisibles par le rôle du Text-to-SQL


def ensure_env_secret(name: str, current: str) -> str:
    """Génère un secret absent de infra/.env et l'y ajoute."""
    if current:
        return current
    value = secrets.token_urlsafe(24)
    with ENV_FILE.open("a", encoding="utf-8") as env:
        env.write(f"\n{name}={value}\n")
    print(f"  {name} généré et ajouté à {ENV_FILE}")
    return value


def ensure_database() -> None:
    maintenance = settings.conninfo.replace(f"dbname={settings.postgres_db}", "dbname=postgres")
    with psycopg.connect(maintenance, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (settings.postgres_db,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.postgres_db)))
            print(f"Base {settings.postgres_db} créée.")


def apply_schema_and_migrations(conn: psycopg.Connection) -> None:
    has_schema = conn.execute("SELECT to_regclass('public.legal_document') IS NOT NULL").fetchone()[0]
    if not has_schema:
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
        print("Schéma complet appliqué (schema.sql).")
        return

    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}

    # Base créée avant le suivi des migrations : la 001 a déjà été
    # appliquée à la main si la colonne est en 1024 dimensions.
    if "001_embedding_bge_m3" not in applied:
        dim = conn.execute(
            "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
            "WHERE attrelid = 'legal_chunk'::regclass AND attname = 'embedding'"
        ).fetchone()[0]
        if dim == f"vector({settings.embedding_dim})":
            conn.execute("INSERT INTO schema_migrations (version) VALUES ('001_embedding_bge_m3')")
            applied.add("001_embedding_bge_m3")

    for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if migration.stem in applied:
            continue
        conn.execute(migration.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (migration.stem,))
        print(f"Migration appliquée : {migration.stem}")


def setup_readonly_role(conn: psycopg.Connection, password: str) -> None:
    role = sql.Identifier(settings.readonly_user)
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (settings.readonly_user,)).fetchone()
    if exists:
        conn.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password)))
    else:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password)))

    db = sql.Identifier(settings.postgres_db)
    statements = [
        sql.SQL("ALTER ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT").format(role),
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role),
        sql.SQL("ALTER ROLE {} SET statement_timeout = {}").format(role, sql.Literal(settings.sql_statement_timeout_ms)),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role),
        sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {}").format(role),
        sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(role),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, role),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role),
    ]
    for statement in statements:
        conn.execute(statement)

    # Droits colonne par colonne : toutes les colonnes utiles, sauf les vecteurs
    # (inutiles au Text-to-SQL et volumineux).
    for table in READONLY_TABLES:
        columns = [row[0] for row in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s "
            "ORDER BY ordinal_position", (table,))
            if row[0] not in HIDDEN_COLUMNS]
        conn.execute(sql.SQL("GRANT SELECT ({}) ON {} TO {}").format(
            sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(table), role))
    print(f"Rôle {settings.readonly_user} : SELECT sur {', '.join(READONLY_TABLES)} uniquement, lecture seule.")


def ensure_first_admin(conn: psycopg.Connection, password: str) -> None:
    """Crée le premier compte administrateur si la table est vide."""
    from app.services.auth import hash_password

    if conn.execute("SELECT count(*) FROM app_user").fetchone()[0]:
        return
    conn.execute(
        "INSERT INTO app_user (username, full_name, password_hash) VALUES (%s, %s, %s)",
        (settings.admin_username, "Administrateur", hash_password(password)),
    )
    print(f"Compte administrateur « {settings.admin_username} » créé (mot de passe : ADMIN_PASSWORD de {ENV_FILE}).")


def main() -> None:
    readonly_password = ensure_env_secret("READONLY_PASSWORD", settings.readonly_password)
    settings.secret_key = ensure_env_secret("SECRET_KEY", settings.secret_key)
    admin_password = ensure_env_secret("ADMIN_PASSWORD", settings.admin_password)

    ensure_database()
    with psycopg.connect(settings.conninfo) as conn:
        apply_schema_and_migrations(conn)
        setup_readonly_role(conn, readonly_password)
        ensure_first_admin(conn, admin_password)
        conn.commit()

    # Vérification : le rôle peut lire mais pas écrire.
    with psycopg.connect(settings.readonly_conninfo.replace(
            f"password={settings.readonly_password}", f"password={readonly_password}")) as ro:
        ro.execute("SELECT count(*) FROM legal_document").fetchone()
        try:
            ro.execute("DELETE FROM legal_document WHERE false")
            raise SystemExit("ERREUR : le rôle en lecture seule peut écrire !")
        except psycopg.errors.Error:
            ro.rollback()
        for table in ("evaluation_log", "app_user", "answer_cache"):
            try:
                ro.execute(f"SELECT count(*) FROM {table}")
                raise SystemExit(f"ERREUR : le rôle en lecture seule voit la table {table} !")
            except psycopg.errors.InsufficientPrivilege:
                ro.rollback()
    print("Vérification OK : lecture autorisée, écriture et tables hors périmètre refusées.")


if __name__ == "__main__":
    main()
