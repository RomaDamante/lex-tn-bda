"""
Dépendances communes des endpoints : connexion à la base, contrôle
d'accès administrateur (session signée, compte actif).
"""

from __future__ import annotations

from collections.abc import Generator

import psycopg
from fastapi import Depends, Header, HTTPException, status
from psycopg.rows import dict_row

from app.core.config import settings
from app.services.auth import AuthError, verify_token


def get_conn() -> Generator[psycopg.Connection, None, None]:
    """Une connexion psycopg par requête, fermée automatiquement."""
    with psycopg.connect(settings.conninfo) as conn:
        yield conn


def require_admin(
    authorization: str | None = Header(default=None),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    """Endpoints d'administration : en-tête « Authorization: Bearer <jeton> »
    d'une session valide, appartenant à un compte encore actif."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Connexion administrateur requise.")
    try:
        username = verify_token(authorization[7:].strip())
    except AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    user = conn.cursor(row_factory=dict_row).execute(
        "SELECT id, username, full_name, is_active FROM app_user WHERE username = %s", (username,)
    ).fetchone()
    if user is None or not user["is_active"]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Compte désactivé ou supprimé.")
    return user
