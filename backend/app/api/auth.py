"""
Connexion des administrateurs et gestion des comptes (section 5.2 :
« l'administrateur peut gérer les utilisateurs »).
"""

from __future__ import annotations

import time

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from app.api.deps import get_conn, require_admin
from app.services.auth import MIN_PASSWORD_LENGTH, create_token, hash_password, verify_password

router = APIRouter(prefix="/api")

USERNAME_PATTERN = r"^[a-z0-9._-]{3,40}$"


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


class UserCreate(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN, description="3 à 40 caractères : minuscules, chiffres, . _ -")
    full_name: str | None = Field(default=None, max_length=120)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=200)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=MIN_PASSWORD_LENGTH, max_length=200)


@router.post("/auth/login")
def login(body: LoginIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    user = conn.cursor(row_factory=dict_row).execute(
        "SELECT id, username, full_name, password_hash, is_active FROM app_user WHERE username = %s",
        (body.username.strip().lower(),),
    ).fetchone()
    # Même message et même coût de calcul que l'identifiant existe ou non.
    valid = verify_password(body.password, user["password_hash"] if user else hash_password("x"))
    if not user or not valid or not user["is_active"]:
        time.sleep(0.5)  # ralentit les essais de mots de passe en série
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Identifiant ou mot de passe incorrect.")
    conn.execute("UPDATE app_user SET last_login_at = now() WHERE id = %s", (user["id"],))
    conn.commit()
    token, expires = create_token(user["username"])
    return {"token": token, "expires_at": expires, "username": user["username"], "full_name": user["full_name"]}


@router.get("/auth/me")
def me(user: dict = Depends(require_admin)) -> dict:
    return {"username": user["username"], "full_name": user["full_name"]}


@router.get("/admin/users")
def list_users(_: dict = Depends(require_admin), conn: psycopg.Connection = Depends(get_conn)) -> list[dict]:
    return conn.cursor(row_factory=dict_row).execute(
        "SELECT id, username, full_name, is_active, created_at, last_login_at FROM app_user ORDER BY id"
    ).fetchall()


@router.post("/admin/users", status_code=201)
def create_user(body: UserCreate, _: dict = Depends(require_admin),
                conn: psycopg.Connection = Depends(get_conn)) -> dict:
    try:
        row = conn.execute(
            "INSERT INTO app_user (username, full_name, password_hash) VALUES (%s, %s, %s) RETURNING id",
            (body.username, body.full_name, hash_password(body.password)),
        ).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "Cet identifiant existe déjà.") from exc
    conn.commit()
    return {"id": row[0], "username": body.username}


@router.patch("/admin/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, current: dict = Depends(require_admin),
                conn: psycopg.Connection = Depends(get_conn)) -> dict:
    if body.is_active is False and user_id == current["id"]:
        raise HTTPException(400, "Vous ne pouvez pas désactiver votre propre compte.")
    updates, params = [], []
    if body.full_name is not None:
        updates.append("full_name = %s")
        params.append(body.full_name)
    if body.is_active is not None:
        updates.append("is_active = %s")
        params.append(body.is_active)
    if body.password is not None:
        updates.append("password_hash = %s")
        params.append(hash_password(body.password))
    if not updates:
        raise HTTPException(400, "Aucune modification demandée.")
    row = conn.execute(
        f"UPDATE app_user SET {', '.join(updates)} WHERE id = %s RETURNING username", (*params, user_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Compte introuvable.")
    conn.commit()
    return {"id": user_id, "username": row[0]}
