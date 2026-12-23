"""
Mémoire des réponses déjà données (performance).

Sur CPU, une réponse du RAG prend 15 à 60 s ; une question identique déjà posée
(exemples de l'accueil, démonstration, plusieurs utilisateurs) est servie
instantanément. Deux niveaux :
- en mémoire vive (le plus rapide) ;
- en base, table answer_cache (migration 006) : la réponse reste disponible après
  un redémarrage du serveur ou du PC.

La clé tient compte de la question (normalisée), de la langue de réponse, des
filtres, du modèle, de la version des consignes (CACHE_VERSION) et de l'« état du
corpus » : dès qu'un article est ajouté, modifié ou réindexé, les anciennes
réponses ne sont plus utilisées (puis supprimées de la base). Les réponses
expirent aussi au bout de ANSWER_CACHE_HOURS. Seules les réponses réussies sont
mémorisées (pas les erreurs ni les requêtes bloquées). Une panne de la table ne
bloque jamais une réponse : la mémoire est alors simplement ignorée.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import threading
import time
from collections import OrderedDict

import psycopg
from psycopg.types.json import Jsonb

from app.core.config import settings

logger = logging.getLogger(__name__)

# À augmenter quand la façon de rédiger les réponses change (consignes, contrôles) :
# les réponses mémorisées avec l'ancienne version ne sont alors plus servies.
CACHE_VERSION = 2

_lock = threading.Lock()
_entries: OrderedDict[str, tuple[float, dict]] = OrderedDict()


def corpus_state(conn: psycopg.Connection) -> str:
    """Empreinte légère du corpus indexé (change à chaque ajout, modification ou réindexation)."""
    row = conn.execute(
        "SELECT (SELECT coalesce(max(id), 0) FROM legal_chunk), (SELECT count(*) FROM legal_chunk), "
        "(SELECT coalesce(max(id), 0) FROM legal_article), (SELECT count(*) FROM legal_article WHERE valid_to IS NULL), "
        "(SELECT count(*) FROM legal_document)"
    ).fetchone()
    return "-".join(str(value) for value in row)


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().rstrip("?؟ ").lower()


def make_key(conn: psycopg.Connection, question: str, **options) -> str:
    return json.dumps([normalize(question), options, settings.llm_model, CACHE_VERSION, corpus_state(conn)],
                      ensure_ascii=False, sort_keys=True, default=str)


def _digest(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _remember(key: str, value: dict) -> None:
    with _lock:
        _entries[key] = (time.time(), copy.deepcopy(value))
        _entries.move_to_end(key)
        while len(_entries) > settings.answer_cache_size:
            _entries.popitem(last=False)


def _from_memory(key: str) -> dict | None:
    with _lock:
        entry = _entries.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if time.time() - stored_at > settings.answer_cache_hours * 3600:
            del _entries[key]
            return None
        _entries.move_to_end(key)
        return copy.deepcopy(value)


def _connect() -> psycopg.Connection:
    # Connexion à part, en autocommit : la mémoire ne dépend pas de la transaction de la requête.
    return psycopg.connect(settings.conninfo, autocommit=True, connect_timeout=3)


def get(key: str, persistent: bool = True) -> dict | None:
    value = _from_memory(key)
    if value is not None or not persistent:
        return value
    try:
        with _connect() as conn:
            row = conn.execute(
                "UPDATE answer_cache SET hits = hits + 1 WHERE cache_key = %s "
                "AND created_at > now() - make_interval(hours => %s) RETURNING result",
                (_digest(key), settings.answer_cache_hours),
            ).fetchone()
    except psycopg.Error as exc:
        logger.warning("Mémoire des réponses (base) indisponible : %s", exc)
        return None
    if row is None:
        return None
    _remember(key, row[0])
    return copy.deepcopy(row[0])


def put(key: str, value: dict, persistent: bool = True) -> None:
    if value.get("error") or value.get("blocked"):
        return
    # Format JSON : identique à ce que l'API renvoie (dates en texte), en mémoire comme en base.
    value = json.loads(json.dumps(value, ensure_ascii=False, default=str))
    _remember(key, value)
    if not persistent:
        return
    question, state = json.loads(key)[0], json.loads(key)[-1]
    try:
        with _connect() as conn:
            conn.execute(
                "INSERT INTO answer_cache (cache_key, question, corpus_state, result) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (cache_key) DO UPDATE SET result = EXCLUDED.result, created_at = now()",
                (_digest(key), question, state, Jsonb(value)),
            )
            # Ménage : réponses expirées ou établies sur un ancien état du corpus.
            conn.execute(
                "DELETE FROM answer_cache WHERE corpus_state <> %s "
                "OR created_at <= now() - make_interval(hours => %s)",
                (state, settings.answer_cache_hours),
            )
    except psycopg.Error as exc:
        logger.warning("Mémoire des réponses (base) indisponible : %s", exc)


def clear(persistent: bool = False) -> None:
    """Vide la mémoire vive ; avec persistent=True, aussi la table answer_cache."""
    with _lock:
        _entries.clear()
    if persistent:
        try:
            with _connect() as conn:
                conn.execute("DELETE FROM answer_cache")
        except psycopg.Error as exc:
            logger.warning("Mémoire des réponses (base) indisponible : %s", exc)
