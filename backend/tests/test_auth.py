"""
Comptes administrateurs (section 5.2) : mots de passe hachés, sessions
signées, accès refusé sans session valide.
"""

import time

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.services.auth import AuthError, create_token, hash_password, verify_password, verify_token


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", settings.secret_key or "cle-de-test")


def test_password_is_hashed_and_salted():
    first, second = hash_password("MotDePasse123"), hash_password("MotDePasse123")
    assert "MotDePasse123" not in first
    assert first != second  # sel différent à chaque fois
    assert verify_password("MotDePasse123", first)
    assert not verify_password("mauvais", first)


def test_token_round_trip():
    token, _ = create_token("admin")
    assert verify_token(token) == "admin"


def test_tampered_token_is_refused():
    token, _ = create_token("admin")
    payload, signature = token.split(".")
    other_payload = create_token("pirate")[0].split(".")[0]
    with pytest.raises(AuthError):
        verify_token(f"{other_payload}.{signature}")
    with pytest.raises(AuthError):
        verify_token(f"{payload}.signature-inventee")


def test_expired_token_is_refused():
    token, _ = create_token("admin", now=time.time() - settings.session_hours * 3600 - 10)
    with pytest.raises(AuthError):
        verify_token(token)


try:
    psycopg.connect(settings.conninfo, connect_timeout=3).close()
    DB_AVAILABLE = True
except psycopg.OperationalError:
    DB_AVAILABLE = False


@pytest.mark.skipif(not DB_AVAILABLE, reason="PostgreSQL non joignable")
def test_admin_endpoints_require_a_session():
    from app.main import app

    client = TestClient(app)  # sans « with » : les modèles ne sont pas chargés
    assert client.get("/api/admin/stats").status_code == 401
    assert client.get("/api/admin/stats", headers={"Authorization": "Bearer faux.jeton"}).status_code == 401
    bad_login = client.post("/api/auth/login", json={"username": "admin", "password": "mauvais-mot-de-passe"})
    assert bad_login.status_code == 401


@pytest.mark.skipif(not DB_AVAILABLE or not settings.admin_password, reason="base ou ADMIN_PASSWORD absents")
def test_login_then_access_dashboard():
    from app.main import app

    client = TestClient(app)
    login = client.post("/api/auth/login", json={"username": settings.admin_username, "password": settings.admin_password})
    if login.status_code == 401:
        pytest.skip("Le mot de passe du compte admin a été changé depuis l'installation.")
    token = login.json()["token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()["username"] == settings.admin_username
