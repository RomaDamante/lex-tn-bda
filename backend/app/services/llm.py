"""
Accès au modèle de langage local (Ollama) -- section 9 du cahier des
charges : exécution locale, aucune API payante, les questions et les
textes restent sur la machine.

L'appel passe par LangChain (ChatOllama), l'orchestrateur retenu
(section 9), avec des messages « system » et « human » séparés : la
séparation instructions / données est la base de la protection contre
l'injection de prompt (section 11).
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama

from app.core.config import settings


class LLMUnavailableError(RuntimeError):
    """Ollama n'est pas lancé ou le modèle n'est pas installé."""


@lru_cache(maxsize=16)
def _client(model: str, max_tokens: int, json_mode: bool, temperature: float) -> ChatOllama:
    return ChatOllama(
        model=model,
        base_url=settings.ollama_base_url,
        temperature=temperature,
        num_predict=max_tokens,
        num_ctx=4096,  # 5 passages + consignes tiennent largement ; plus petit = plus rapide sur CPU
        format="json" if json_mode else "",
        # Le modèle reste en mémoire entre deux questions (Ollama le décharge sinon après
        # 5 min, et le rechargement coûte 5 à 9 s sur CPU).
        keep_alive=settings.llm_keep_alive,
        client_kwargs={"timeout": settings.llm_timeout_s},
    )


def chat(system: str, user: str, max_tokens: int = 700, json_mode: bool = False, model: str | None = None,
         temperature: float | None = None) -> str:
    """Envoie un message système + un message utilisateur, renvoie le texte.
    model : par défaut le LLM de rédaction (settings.llm_model) ;
    temperature : par défaut settings.llm_temperature (0 = résultat reproductible)."""
    model = model or settings.llm_model
    temperature = settings.llm_temperature if temperature is None else temperature
    try:
        response = _client(model, max_tokens, json_mode, temperature).invoke(
            [SystemMessage(content=system), HumanMessage(content=user)]
        )
    except (httpx.ConnectError, ConnectionError) as exc:
        raise LLMUnavailableError(
            f"Ollama injoignable sur {settings.ollama_base_url} : lancez Ollama (« ollama serve »)."
        ) from exc
    except httpx.TimeoutException as exc:
        raise LLMUnavailableError(
            f"Le modèle {model} n'a pas répondu en {settings.llm_timeout_s} s (machine surchargée ?)."
        ) from exc
    except Exception as exc:  # ResponseError d'Ollama : modèle absent, etc.
        if "not found" in str(exc).lower():
            raise LLMUnavailableError(f"Modèle {model} absent : « ollama pull {model} ».") from exc
        raise
    return str(response.content).strip()


def stream_chat(system: str, user: str, max_tokens: int = 700, model: str | None = None,
                temperature: float | None = None) -> Iterator[str]:
    """Comme chat(), mais renvoie le texte morceau par morceau (affichage progressif)."""
    model = model or settings.llm_model
    temperature = settings.llm_temperature if temperature is None else temperature
    try:
        for chunk in _client(model, max_tokens, False, temperature).stream(
            [SystemMessage(content=system), HumanMessage(content=user)]
        ):
            if chunk.content:
                yield str(chunk.content)
    except (httpx.ConnectError, ConnectionError) as exc:
        raise LLMUnavailableError(
            f"Ollama injoignable sur {settings.ollama_base_url} : lancez Ollama (« ollama serve »)."
        ) from exc
    except httpx.TimeoutException as exc:
        raise LLMUnavailableError(
            f"Le modèle {model} n'a pas répondu en {settings.llm_timeout_s} s (machine surchargée ?)."
        ) from exc


def warm_up() -> None:
    """Charge le modèle de rédaction dans Ollama dès le démarrage de l'API (requête vide,
    sans génération) : la première question n'attend pas le chargement."""
    try:
        httpx.post(f"{settings.ollama_base_url}/api/generate",
                   json={"model": settings.llm_model, "keep_alive": settings.llm_keep_alive}, timeout=120)
    except httpx.HTTPError:
        pass   # Ollama pas encore lancé : le modèle sera chargé à la première question


def status() -> dict:
    """État d'Ollama et du modèle configuré (endpoint /health)."""
    try:
        response = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=3)
        models = [m["name"] for m in response.json().get("models", [])]
    except (httpx.HTTPError, ValueError):
        return {"ollama": "unreachable", "model": settings.llm_model, "model_installed": False}
    return {
        "ollama": "ok",
        "model": settings.llm_model,
        "model_installed": settings.llm_model in models,
        "sql_model": settings.sql_llm_model,
        "sql_model_installed": settings.sql_llm_model in models,
    }
