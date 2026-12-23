"""
Gestion de la connexion à la base de données PostgreSQL.

Utilise SQLAlchemy uniquement pour la gestion de connexion/session ;
les requêtes elles-mêmes (notamment pour le RAG et le Text-to-SQL)
seront écrites en SQL explicite pour garder un contrôle total,
conformément à la section 11 (Sécurité) du cahier des charges.
"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Fournit une session de base de données pour une requête FastAPI,
    et la ferme automatiquement une fois la requête terminée."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
