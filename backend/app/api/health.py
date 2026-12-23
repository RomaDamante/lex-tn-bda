"""
Endpoint de santé : vérifie que l'API répond, que la base est
joignable et indique l'état du corpus et du LLM local (Ollama).
"""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.services import llm

router = APIRouter()


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    chunks = db.execute(text("SELECT count(*) FROM legal_chunk")).scalar_one()
    return {
        "status": "ok",
        "database": "connected",
        "indexed_chunks": chunks,
        "embedding_model": settings.embedding_model,
        "llm": llm.status(),
    }
