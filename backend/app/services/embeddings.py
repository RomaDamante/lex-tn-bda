"""
Service d'embeddings multilingues (FR/AR) -- recherche sémantique (F3).

Le même modèle sert à vectoriser les chunks lors de l'indexation
(scripts/03_chunk_and_embed.py) et les questions lors de la recherche
(scripts/04_test_recherche_rag.py, puis le moteur RAG en semaine 4).
Les vecteurs sont normalisés : la distance cosinus de pgvector (<=>)
est donc directement exploitable.
"""

from __future__ import annotations

from functools import lru_cache

from sentence_transformers import SentenceTransformer

from app.core.config import settings


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """Charge le modèle une seule fois (téléchargé au premier appel).

    Le cache local est essayé d'abord : sinon transformers interroge le
    Hub à chaque démarrage et télécharge en plus une conversion
    safetensors du modèle (2,3 Go inutiles)."""
    try:
        model = SentenceTransformer(settings.embedding_model, device="cpu", local_files_only=True)
    except OSError:
        model = SentenceTransformer(settings.embedding_model, device="cpu")
    # Les chunks font au plus ~1000 caractères : 512 tokens suffisent
    # et accélèrent nettement le calcul sur CPU.
    model.max_seq_length = 512
    return model


def embed_texts(texts: list[str], batch_size: int = 16, show_progress: bool = False) -> list[list[float]]:
    vectors = get_model().encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=show_progress,
    )
    return vectors.tolist()


def embed_query(question: str) -> list[float]:
    return embed_texts([question])[0]


def to_pgvector(vector: list[float]) -> str:
    """Format texte accepté par pgvector : '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.7f}" for x in vector) + "]"
