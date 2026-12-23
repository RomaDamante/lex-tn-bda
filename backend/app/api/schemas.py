"""
Schémas Pydantic des requêtes de l'API (validation des entrées).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.services.retrieval import SearchFilters

Language = Literal["fr", "ar"]
SearchMode = Literal["lexical", "semantic", "hybrid"]


class FiltersIn(BaseModel):
    document_type: str | None = None
    domain: str | None = None
    language: Language | None = None
    document_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None

    def to_filters(self) -> SearchFilters:
        return SearchFilters(**self.model_dump())


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    answer_language: Language | None = Field(default=None, description="Langue de la réponse (par défaut : celle de la question)")
    engine: Literal["auto", "rag", "text_to_sql"] = "auto"
    mode: SearchMode | None = Field(default=None, description="Stratégie de recherche (défaut : RAG_RETRIEVAL_MODE)")
    k: int | None = Field(default=None, ge=1, le=10, description="Nombre de passages (défaut : RAG_TOP_K)")
    filters: FiltersIn | None = None


class ArticleIn(BaseModel):
    article_number: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1)


class DocumentImport(BaseModel):
    """Import d'un document par l'administrateur (F1)."""
    document_title: str = Field(min_length=2, max_length=1000)
    document_type: str = Field(min_length=2, max_length=50, examples=["loi", "decret", "code"])
    reference_number: str | None = Field(default=None, max_length=200)
    publication_date: date | None = None
    language: Language
    domain: str | None = Field(default=None, max_length=50)
    source_url: str = Field(min_length=5, max_length=1000)
    articles: list[ArticleIn] = Field(min_length=1)
    replace: bool = Field(default=False, description="Remplacer les articles si le document existe déjà")
    index: bool = Field(default=True, description="Lancer l'indexation (chunks + embeddings) après l'import")


class IndexIn(BaseModel):
    reset: bool = False
    document_id: int | None = None
