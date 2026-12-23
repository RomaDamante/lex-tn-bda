"""
Point d'entrée de l'API FastAPI (architecture conceptuelle, section 8) :

    Interface React -> FastAPI -> AI Router -> RAG Engine / Text-to-SQL
                                            -> PostgreSQL (relationnel + pgvector) + LLM local (Ollama)

Documentation interactive : http://localhost:8000/docs
"""

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.ask import router as ask_router
from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.search import router as search_router
from app.core.config import settings


def _warm_up_models() -> None:
    """Charge les modèles dès le démarrage (embedding, reranking, LLM dans Ollama),
    pour que la première question ne paie pas leur chargement."""
    from app.services import llm
    from app.services.embeddings import get_model
    from app.services.reranker import get_reranker

    llm.warm_up()
    get_model()
    get_reranker()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    threading.Thread(target=_warm_up_models, daemon=True).start()
    yield


app = FastAPI(
    title=settings.app_name,
    description="Recherche et interrogation bilingues (FR/AR) des textes juridiques tunisiens : RAG + Text-to-SQL.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(health_router, tags=["santé"])
app.include_router(ask_router, tags=["questions (RAG / Text-to-SQL)"])
app.include_router(search_router, tags=["recherche"])
app.include_router(documents_router, tags=["corpus"])
app.include_router(auth_router, tags=["administration"])
app.include_router(admin_router, tags=["administration"])


@app.get("/")
def root() -> dict:
    return {"message": settings.app_name, "docs": "/docs"}
