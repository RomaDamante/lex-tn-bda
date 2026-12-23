"""
Reranking des passages candidats (dernière étape de F9).

Un cross-encoder lit la question ET le passage ensemble : plus précis
que la similarité d'embeddings, mais trop lent pour tout le corpus. On
ne l'applique donc qu'aux ~30 candidats issus de la fusion hybride.

Modèle : cross-encoder multilingue entraîné sur mMARCO (français et
arabe inclus). S'il ne peut pas être chargé (hors ligne...), la
recherche continue sans reranking plutôt que d'échouer.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from sentence_transformers import CrossEncoder

from app.core.config import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoder | None:
    if not settings.reranker_model:
        return None
    try:
        try:
            return CrossEncoder(settings.reranker_model, device="cpu", max_length=512, local_files_only=True)
        except OSError:
            return CrossEncoder(settings.reranker_model, device="cpu", max_length=512)
    except Exception as exc:  # modèle absent et pas de réseau, etc.
        logger.warning("Reranker indisponible (%s) : recherche hybride sans reranking.", exc)
        return None


def rerank(query: str, candidates: list) -> list:
    """Réordonne des SearchResult selon le score du cross-encoder."""
    model = get_reranker()
    if model is None or not candidates:
        return candidates
    scores = model.predict([(query, c.content) for c in candidates], batch_size=16)
    for candidate, score in zip(candidates, scores):
        candidate.scores["rerank"] = round(float(score), 4)
        candidate.score = float(score)
    return sorted(candidates, key=lambda c: c.score, reverse=True)
