"""
Authentification des administrateurs (section 5.2 : gestion des
utilisateurs ; section 11 : sécurité).

- Mots de passe : empreinte PBKDF2-SHA256 salée (bibliothèque standard
  hashlib), jamais stockés en clair ; comparaison à temps constant.
- Session : jeton signé HMAC-SHA256 avec SECRET_KEY (infra/.env),
  contenant l'identifiant et une date d'expiration. Aucun état côté
  serveur : un jeton modifié ou expiré est refusé.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from app.core.config import settings

PBKDF2_ITERATIONS = 260_000
MIN_PASSWORD_LENGTH = 8


class AuthError(ValueError):
    """Identifiants ou jeton invalides."""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, expected = stored.split("$")
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), _unb64(salt), int(iterations))
    return hmac.compare_digest(digest, _unb64(expected))


def create_token(username: str, now: float | None = None) -> tuple[str, int]:
    """Jeton de session « données.signature » ; renvoie (jeton, expiration en secondes epoch)."""
    expires = int((now or time.time()) + settings.session_hours * 3600)
    payload = _b64(json.dumps({"sub": username, "exp": expires}, separators=(",", ":")).encode())
    return f"{payload}.{_sign(payload)}", expires


def verify_token(token: str, now: float | None = None) -> str:
    """Renvoie l'identifiant contenu dans un jeton valide, sinon lève AuthError."""
    try:
        payload, signature = token.split(".")
    except ValueError as exc:
        raise AuthError("Jeton mal formé.") from exc
    if not hmac.compare_digest(signature, _sign(payload)):
        raise AuthError("Jeton invalide.")
    data = json.loads(_unb64(payload))
    if data.get("exp", 0) < (now or time.time()):
        raise AuthError("Session expirée : reconnectez-vous.")
    return data["sub"]


def _sign(payload: str) -> str:
    if not settings.secret_key:
        raise AuthError("SECRET_KEY absent : lancer scripts/00_setup_database.py.")
    return _b64(hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).digest())


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
