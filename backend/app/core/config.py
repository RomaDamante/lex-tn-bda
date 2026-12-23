"""
Configuration centralisée du backend.

Toutes les valeurs sensibles ou qui varient selon l'environnement
(mot de passe de la base, hôte, etc.) sont lues depuis un fichier
.env plutôt qu'écrites en dur dans le code.
"""

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# infra/.env, quel que soit le dossier depuis lequel on lance le code
ENV_FILE = Path(__file__).resolve().parents[3] / "infra" / ".env"


class Settings(BaseSettings):
    # --- Base de données ---
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "projet_juridique"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    # --- Rôle en lecture seule du Text-to-SQL (section 11) ---
    readonly_user: str = "readonly_text_to_sql"
    readonly_password: str = ""         # défini dans infra/.env par 00_setup_database.py
    sql_statement_timeout_ms: int = 5000
    sql_max_rows: int = 200

    # --- Embeddings (section 9 : candidats multilingual-e5-large / bge-m3) ---
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024           # doit correspondre à VECTOR(n) dans schema.sql

    # --- LLM local via Ollama (section 9 : candidats Llama 3.1, Mistral, Qwen2.5) ---
    ollama_base_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen2.5:3b"
    # Génération SQL : variante « coder » de Qwen2.5, nettement plus fiable en SQL à taille égale
    sql_llm_model: str = "qwen2.5-coder:3b"
    llm_temperature: float = 0.0       # réponses reproductibles : une même question, une même réponse
    llm_timeout_s: int = 900           # CPU sans GPU : une génération peut prendre plusieurs minutes
    llm_keep_alive: str = "60m"        # modèle gardé en mémoire (rechargement : 5 à 9 s sur CPU)
    # Réponses mémorisées : une question identique déjà posée est servie instantanément, même
    # après un redémarrage (table answer_cache). Plus utilisées dès que le corpus indexé change,
    # et au bout de answer_cache_hours (30 jours). answer_cache_size : entrées en mémoire vive.
    answer_cache_size: int = 256
    answer_cache_hours: int = 720

    # --- Recherche / RAG ---
    rag_top_k: int = 5
    # Longueur maximale d'un passage transmis au LLM : la lecture du prompt domine le temps de
    # réponse sur CPU (~40 tokens/s), les articles très longs sont coupés à une fin de phrase.
    rag_source_max_chars: int = 1500
    # Stratégie de recherche du RAG : la sémantique (bge-m3) obtient les meilleurs
    # résultats de l'évaluation (Hit@1 0,93 contre 0,83 pour l'hybride + reranking) et
    # est la plus rapide ; 'hybrid' et 'lexical' restent disponibles (comparaison F9).
    rag_retrieval_mode: str = "semantic"
    # Exploration de l'index HNSW (pgvector hnsw.ef_search, défaut 40) : 200 = résultats exacts sur le corpus
    hnsw_ef_search: int = 200
    # Poids du classement lexical dans la fusion hybride (sémantique = 1) ; fixé par l'évaluation
    hybrid_lexical_weight: float = 1.0
    # Cross-encoder multilingue (mMARCO, FR/AR) pour le reranking F9 ; vide = désactivé
    reranker_model: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
    # En dessous de ce score sémantique, aucun passage n'est jugé pertinent :
    # le RAG répond qu'il ne trouve pas l'information au lieu d'inventer.
    rag_min_similarity: float = 0.45
    # Textes récents signalés sous une réponse : similarité minimale question / titre

    # --- Administration (F1, section 5.2) : comptes administrateurs ---
    secret_key: str = ""                # signe les sessions ; généré dans infra/.env par 00_setup_database.py
    session_hours: int = 8              # durée d'une session administrateur
    admin_username: str = "admin"       # premier compte, créé par 00_setup_database.py
    admin_password: str = ""            # mot de passe initial (généré dans infra/.env s'il est absent)

    # --- Application ---
    app_name: str = "Système juridique intelligent bilingue"
    debug: bool = True
    cors_origins: str = "http://localhost:5173"

    @field_validator("ollama_base_url")
    @classmethod
    def _ipv4_localhost(cls, url: str) -> str:
        """Sous Windows, « localhost » est d'abord tenté en IPv6 (::1) alors qu'Ollama écoute en
        IPv4 : ~2 s perdues à chaque connexion. On s'adresse directement à 127.0.0.1."""
        return url.replace("//localhost", "//127.0.0.1")

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_url(self) -> str:
        """Construit l'URL de connexion SQLAlchemy/psycopg à partir des champs ci-dessus."""
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def conninfo(self) -> str:
        """Chaîne de connexion psycopg (utilisateur principal)."""
        return (
            f"host={self.postgres_host} port={self.postgres_port} dbname={self.postgres_db} "
            f"user={self.postgres_user} password={self.postgres_password}"
        )

    @property
    def readonly_conninfo(self) -> str:
        """Chaîne de connexion psycopg du rôle en lecture seule (Text-to-SQL)."""
        return (
            f"host={self.postgres_host} port={self.postgres_port} dbname={self.postgres_db} "
            f"user={self.readonly_user} password={self.readonly_password}"
        )


# Instance unique, importée partout ailleurs dans le backend
settings = Settings()
