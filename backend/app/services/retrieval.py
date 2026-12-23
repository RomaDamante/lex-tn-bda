"""
Recherche de passages juridiques dans legal_chunk -- F2, F3, F9.

Trois stratégies, comparables sur le même jeu de questions (section 12) :
- lexical  : tsvector / tsquery PostgreSQL (français racinisé, arabe
             normalisé par normalize_arabic) ;
- semantic : similarité cosinus des embeddings bge-m3 (pgvector) ;
- hybrid   : fusion des deux classements (Reciprocal Rank Fusion), puis
             reranking optionnel par un cross-encoder multilingue.

Toutes acceptent les mêmes filtres de métadonnées (type, domaine,
langue, document, dates) : « Metadata Filtering » de F9.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date

import psycopg
from psycopg import sql

from app.core.config import settings
from app.services.embeddings import embed_query, to_pgvector
from app.services.language import detect_language
from app.services.reranker import rerank as cross_encoder_rerank

RRF_K = 60  # constante usuelle de la Reciprocal Rank Fusion
CANDIDATES = 30  # candidats par stratégie avant fusion / reranking

# Versions des articles (données temporelles) : la recherche porte sur TOUTES les
# versions (h : version touchée), mais chaque résultat est remplacé par la version
# EN VIGUEUR du même article (a). Ainsi une question en français retrouve l'ancien
# texte français d'un article, et c'est sa version actuelle (ex. le texte officiel
# arabe de 2025) qui est présentée. Un passage d'une version remplacée est donc
# remplacé par l'article en vigueur entier. De même pour un passage de traduction
# indicative (metadata.translation) : c'est le texte officiel qui est présenté.
RESULT_COLUMNS = sql.SQL("""
    c.id AS chunk_id,
    CASE WHEN a.id = h.id AND NOT COALESCE((c.metadata->>'translation')::boolean, false)
         THEN c.content ELSE a.content END AS content,
    CASE WHEN a.id = h.id AND NOT COALESCE((c.metadata->>'translation')::boolean, false)
         THEN c.language ELSE COALESCE(a.language, d.language) END AS language,
    a.translation_fr,
    c.metadata,
    a.id AS article_id, a.article_number, a.valid_from, a.note AS article_note,
    d.id AS document_id, d.title AS document_title, d.document_type, d.domain,
    d.reference_number, d.publication_date, d.source_url,
    m.id AS amended_by_id, m.reference_number AS amended_by_reference, m.title AS amended_by_title
""")
# m : texte qui a introduit la version en vigueur (loi modificative), s'il y en a un
FROM_CLAUSE = sql.SQL("""
    FROM legal_chunk c
    JOIN legal_article h ON h.id = c.article_id
    JOIN LATERAL (
        SELECT cur.* FROM legal_article cur
        WHERE cur.document_id = h.document_id AND cur.article_number = h.article_number AND cur.valid_to IS NULL
        ORDER BY cur.id DESC LIMIT 1
    ) a ON true
    JOIN legal_document d ON d.id = a.document_id
    LEFT JOIN legal_document m ON m.id = a.amended_by_document_id
""")

# Abréviations juridiques courantes : complétées par leur forme longue avant la recherche
ABBREVIATIONS = {
    r"\bCDD\b": "contrat de travail à durée déterminée",
    r"\bCDI\b": "contrat de travail à durée indéterminée",
    r"\bSMIG\b": "salaire minimum interprofessionnel garanti",
    r"\bSMAG\b": "salaire minimum agricole garanti",
    r"\bTVA\b": "taxe sur la valeur ajoutée",
    r"\bIRPP\b": "impôt sur le revenu des personnes physiques",
    r"\bCNSS\b": "caisse nationale de sécurité sociale",
    r"\bJORT\b": "journal officiel de la République tunisienne",
}


def expand_abbreviations(query: str) -> str:
    expansions = [full for pattern, full in ABBREVIATIONS.items() if re.search(pattern, query, re.IGNORECASE)]
    return f"{query} ({'; '.join(expansions)})" if expansions else query


@dataclass
class SearchFilters:
    document_type: str | None = None
    domain: str | None = None
    language: str | None = None          # langue des passages ('fr' / 'ar')
    document_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None

    def where(self) -> tuple[sql.Composable, dict]:
        clauses: list[sql.Composable] = []
        params: dict = {}
        mapping = {
            "document_type": "d.document_type = %(document_type)s",
            "domain": "d.domain = %(domain)s",
            "language": "c.language = %(language)s",
            "document_id": "d.id = %(document_id)s",
            "date_from": "d.publication_date >= %(date_from)s",
            "date_to": "d.publication_date <= %(date_to)s",
        }
        for name, condition in mapping.items():
            value = getattr(self, name)
            if value is not None:
                clauses.append(sql.SQL(condition))
                params[name] = value
        return sql.SQL(" AND ").join(clauses), params


@dataclass
class SearchResult:
    chunk_id: int
    article_id: int
    document_id: int
    document_title: str
    document_type: str
    domain: str | None
    reference_number: str | None
    publication_date: date | None
    article_number: str
    content: str
    language: str
    source_url: str | None
    score: float
    scores: dict = field(default_factory=dict)  # score par stratégie (traçabilité)
    valid_from: date | None = None              # date d'entrée en vigueur de cette version
    amended_by_id: int | None = None            # texte ayant introduit cette version
    amended_by_reference: str | None = None
    amended_by_title: str | None = None
    article_note: str | None = None             # modification partielle signalée
    translation_fr: str | None = None           # traduction française indicative d'un article arabe

    @property
    def citation(self) -> str:
        """Référence affichée à l'utilisateur (F7)."""
        return f"{self.document_title} – {self.article_number}"

    @property
    def version_label(self) -> str:
        """Version de l'article, transmise au LLM avec le passage."""
        if self.valid_from and self.amended_by_reference:
            return f"version en vigueur depuis le {self.valid_from:%d/%m/%Y}, issue de la {self.amended_by_reference}"
        if self.document_type == "code":
            return "texte consolidé du code"
        if self.document_type == "constitution":
            return "texte de la Constitution"
        return f"texte de la {self.reference_number or self.document_title}"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["citation"] = self.citation
        for key in ("publication_date", "valid_from"):
            data[key] = data[key].isoformat() if data[key] else None
        return data


def _rows_to_results(rows: list[dict], score_key: str) -> list[SearchResult]:
    results = []
    for row in rows:
        score = float(row["score"])
        results.append(
            SearchResult(
                chunk_id=row["chunk_id"], article_id=row["article_id"], document_id=row["document_id"],
                document_title=row["document_title"], document_type=row["document_type"], domain=row["domain"],
                reference_number=row["reference_number"], publication_date=row["publication_date"],
                article_number=row["article_number"], content=row["content"], language=row["language"],
                source_url=(row["metadata"] or {}).get("source_url") or row["source_url"],
                score=score, scores={score_key: round(score, 4)},
                valid_from=row["valid_from"], amended_by_id=row["amended_by_id"],
                amended_by_reference=row["amended_by_reference"], amended_by_title=row["amended_by_title"],
                article_note=row["article_note"], translation_fr=row.get("translation_fr"),
            )
        )
    return results


def _where(filters: SearchFilters | None, *conditions: str) -> tuple[sql.Composable, dict]:
    """Clause WHERE : conditions fixes + filtres de métadonnées."""
    extra, params = (filters or SearchFilters()).where()
    parts = [sql.SQL(c) for c in conditions] + ([extra] if params else [])
    return sql.SQL("WHERE ") + sql.SQL(" AND ").join(parts), params


# Mots vides arabes (forme normalisée) : la configuration 'simple' de
# PostgreSQL ne les retire pas, contrairement à 'french'.
ARABIC_STOPWORDS = {
    "في", "من", "على", "الي", "عن", "ان", "او", "ما", "ماذا", "هل", "كيف", "متي", "اين", "لماذا", "هي", "هو",
    "التي", "الذي", "الذين", "ذلك", "هذا", "هذه", "تلك", "مع", "كل", "به", "بها", "له", "لها", "قد", "لا", "لم",
    "لن", "ثم", "اذا", "عند", "بين", "حتي", "كان", "يكون", "تكون", "وفق", "حسب", "اي", "وما", "وهي", "وهو", "ال",
}


def _strip_arabic_stopwords(query: str) -> str:
    if detect_language(query) != "ar":
        return query
    words = query.split()
    normalized = [unicodedata.normalize("NFKC", w).strip("؟?!.,،؛:") for w in words]
    kept = [w for w, n in zip(words, normalized) if _normalize_ar(n) not in ARABIC_STOPWORDS]
    return " ".join(kept) or query


def _normalize_ar(word: str) -> str:
    """Version Python de normalize_arabic() (schema.sql), pour les mots vides."""
    word = re.sub(r"[ً-ْٰـ]", "", word)
    return word.translate(str.maketrans("أإآٱىة", "اااايه"))


def lexical_search(
    conn: psycopg.Connection, query: str, k: int = 5, filters: SearchFilters | None = None, match_all: bool = False
) -> list[SearchResult]:
    """Recherche plein texte. match_all=True : tous les mots doivent être
    présents (recherche par mots-clés, F2, syntaxe « web » : guillemets,
    OR, -mot) ; False : au moins un mot, classement par pertinence
    (adapté aux questions en langage naturel, utilisé par l'hybride).

    La requête est analysée deux fois -- en français (racinisation) et
    en arabe normalisé -- et les deux tsquery sont combinées par OU (||) :
    un passage français ou arabe peut donc correspondre."""
    if match_all:
        tsquery = sql.SQL(
            "(websearch_to_tsquery('french', %(q)s) || websearch_to_tsquery('simple', normalize_arabic(%(q)s)))"
        )
    else:
        # plainto_tsquery produit « a & b & c » : on le transforme en « a | b | c ».
        tsquery = sql.SQL(
            "(replace(plainto_tsquery('french', %(q)s)::text, ' & ', ' | ')::tsquery"
            " || replace(plainto_tsquery('simple', normalize_arabic(%(q)s))::text, ' & ', ' | ')::tsquery)"
        )
        query = _strip_arabic_stopwords(query)
    where, params = _where(filters, "c.search_vector @@ q.tsq")
    query_sql = sql.SQL("""
        WITH q AS (SELECT {tsquery} AS tsq)
        SELECT {cols}, ts_rank_cd(c.search_vector, q.tsq, 32) AS score
        {from_} CROSS JOIN q
        {where}
        ORDER BY score DESC, c.id
        LIMIT %(k)s
    """).format(tsquery=tsquery, cols=RESULT_COLUMNS, from_=FROM_CLAUSE, where=where)
    rows = conn.cursor(row_factory=psycopg.rows.dict_row).execute(query_sql, {**params, "q": query, "k": k}).fetchall()
    return _rows_to_results(rows, "lexical")


def semantic_search(
    conn: psycopg.Connection, query: str, k: int = 5, filters: SearchFilters | None = None,
    query_vector: list[float] | None = None,
) -> list[SearchResult]:
    """Plus proches voisins par distance cosinus (index HNSW pgvector)."""
    vector = to_pgvector(query_vector or embed_query(query))
    where, params = _where(filters, "c.embedding IS NOT NULL")
    query_sql = sql.SQL("""
        SELECT {cols}, 1 - (c.embedding <=> %(v)s::vector) AS score
        {from_}
        {where}
        ORDER BY c.embedding <=> %(v)s::vector
        LIMIT %(k)s
    """).format(cols=RESULT_COLUMNS, from_=FROM_CLAUSE, where=where)
    with conn.transaction():
        # pgvector >= 0.8 : poursuit le parcours de l'index HNSW tant que
        # les filtres n'ont pas fourni k résultats.
        conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
        # Largeur d'exploration du graphe HNSW (défaut pgvector : 40). Avec 40, des articles
        # pertinents étaient manqués (ex. Constitution, art. 41 : 0,57 trouvé au lieu de 0,61) ;
        # avec ~3 000 passages, 200 donne le résultat exact pour un coût négligeable.
        conn.execute(sql.SQL("SET LOCAL hnsw.ef_search = {}").format(sql.Literal(settings.hnsw_ef_search)))
        rows = conn.cursor(row_factory=psycopg.rows.dict_row).execute(query_sql, {**params, "v": vector, "k": k}).fetchall()
    return sorted(_rows_to_results(rows, "semantic"), key=lambda r: r.score, reverse=True)


def reciprocal_rank_fusion(
    rankings: list[list[SearchResult]], weights: list[float] | None = None, k: int = RRF_K
) -> list[SearchResult]:
    """Fusion RRF pondérée : score = somme des poids / (k + rang)."""
    weights = weights or [1.0] * len(rankings)
    fused: dict[int, SearchResult] = {}
    totals: dict[int, float] = {}
    for ranking, weight in zip(rankings, weights):
        for rank, result in enumerate(ranking, start=1):
            totals[result.chunk_id] = totals.get(result.chunk_id, 0.0) + weight / (k + rank)
            if result.chunk_id in fused:
                fused[result.chunk_id].scores.update(result.scores)
            else:
                fused[result.chunk_id] = result
    for chunk_id, result in fused.items():
        result.score = totals[chunk_id]
        result.scores["rrf"] = round(totals[chunk_id], 5)
    return sorted(fused.values(), key=lambda r: r.score, reverse=True)


def hybrid_search(
    conn: psycopg.Connection, query: str, k: int = 5, filters: SearchFilters | None = None,
    rerank: bool = True, query_vector: list[float] | None = None, lexical_weight: float | None = None,
) -> list[SearchResult]:
    """Keyword Search + Vector Search + Metadata Filtering -> fusion RRF
    pondérée -> Reranking -> Top-K (F9)."""
    lexical_weight = settings.hybrid_lexical_weight if lexical_weight is None else lexical_weight
    lexical = lexical_search(conn, query, CANDIDATES, filters)
    semantic = semantic_search(conn, query, CANDIDATES, filters, query_vector=query_vector)
    fused = reciprocal_rank_fusion([lexical, semantic], [lexical_weight, 1.0])
    if rerank:
        fused = cross_encoder_rerank(query, fused[:CANDIDATES])
    return fused[:k]


def search(
    conn: psycopg.Connection, query: str, mode: str = "semantic", k: int = 5,
    filters: SearchFilters | None = None, rerank: bool = True,
) -> list[SearchResult]:
    if mode == "lexical":
        # Mots-clés : tous les mots d'abord ; pour une question en langage
        # naturel (aucun passage ne contient tous les mots), au moins un mot.
        results = (lexical_search(conn, query, k * 2, filters, match_all=True)
                   or lexical_search(conn, query, k * 2, filters, match_all=False))
    elif mode == "semantic":
        results = semantic_search(conn, expand_abbreviations(query), k * 2, filters)
    elif mode == "hybrid":
        results = hybrid_search(conn, expand_abbreviations(query), k * 2, filters, rerank=rerank)
    else:
        raise ValueError(f"Mode de recherche inconnu : {mode}")
    return dedupe_versions(results)[:k]


def dedupe_versions(results: list[SearchResult]) -> list[SearchResult]:
    """Un ancien et un nouveau passage d'un même article renvoient tous deux à la
    version en vigueur : un seul résultat est gardé (le mieux classé)."""
    seen: set[tuple[int, str]] = set()
    unique = []
    for result in results:
        key = (result.article_id, result.content[:80])
        if key not in seen:
            seen.add(key)
            unique.append(result)
    return unique
