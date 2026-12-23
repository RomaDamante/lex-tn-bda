"""Performance : affichage progressif (flux) et mémoire des réponses."""

import psycopg
import pytest

from app.core.config import settings
from app.services import answer_cache, rag

try:
    psycopg.connect(settings.conninfo, connect_timeout=3).close()
    DB = True
except psycopg.OperationalError:
    DB = False


def test_cache_returns_copies_and_skips_errors():
    answer_cache.clear()
    answer_cache.put("k1", {"answer": "six mois [1]", "sources": [{"cited": True}]}, persistent=False)
    first = answer_cache.get("k1", persistent=False)
    first["sources"][0]["cited"] = False             # modifier la copie ne touche pas la mémoire
    assert answer_cache.get("k1", persistent=False)["sources"][0]["cited"] is True
    answer_cache.put("k2", {"answer": None, "blocked": True}, persistent=False)
    assert answer_cache.get("k2", persistent=False) is None
    answer_cache.clear()


def _has_cache_table() -> bool:
    try:
        with psycopg.connect(settings.conninfo, connect_timeout=3) as conn:
            return conn.execute("SELECT to_regclass('answer_cache') IS NOT NULL").fetchone()[0]
    except psycopg.OperationalError:
        return False


@pytest.mark.skipif(not DB or not _has_cache_table(), reason="table answer_cache absente (migration 006)")
def test_answer_survives_restart_and_follows_corpus():
    import datetime
    question = "question de test mémoire permanente ?"
    with psycopg.connect(settings.conninfo) as conn:
        key = answer_cache.make_key(conn, question, engine="rag")
    try:
        answer_cache.put(key, {"answer": "six mois [1]", "date": datetime.date(2025, 5, 23)})
        answer_cache.clear()                                  # « redémarrage » : mémoire vive vidée
        result = answer_cache.get(key)
        assert result == {"answer": "six mois [1]", "date": "2025-05-23"}
        # Autre état du corpus : la réponse n'est pas servie.
        other = key.replace(key.rsplit('"', 2)[-2], "0-0-0-0-0")
        answer_cache.clear()
        assert answer_cache.get(other) is None
    finally:
        with psycopg.connect(settings.conninfo, autocommit=True) as conn:
            conn.execute("DELETE FROM answer_cache WHERE question = %s", (answer_cache.normalize(question),))
        answer_cache.clear()


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_cache_key_normalizes_question_and_follows_corpus():
    with psycopg.connect(settings.conninfo) as conn:
        a = answer_cache.make_key(conn, "Quelle est la période d'essai ?", engine="rag")
        b = answer_cache.make_key(conn, "  quelle est la période   d'essai", engine="rag")
        c = answer_cache.make_key(conn, "Quelle est la période d'essai ?", engine="text_to_sql")
    assert a == b and a != c


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_stream_sends_sources_first_then_tokens_then_verified_answer(monkeypatch):
    pieces = ["La durée maximale ", "est de six mois, ", "renouvelable une seule fois [1]."]
    monkeypatch.setattr(rag.llm, "stream_chat", lambda system, user: iter(pieces))
    with psycopg.connect(settings.conninfo) as conn:
        events = list(rag.stream_answer(conn, "Quelle est la durée maximale de la période d'essai ?", log=False))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "sources" and kinds[-1] == "final" and kinds.count("token") == len(pieces)
    final = events[-1]["result"]
    assert final["answer"] == "".join(pieces)
    assert final["sources"][0]["article_number"] == "Article 6-3" and final["sources"][0]["cited"]
    assert final["unverified_figures"] == []


def test_long_sources_are_shortened_at_sentence_end():
    text = "Première phrase du texte. " * 100
    short = rag.shorten(text, 300)
    assert len(short) <= 310 and short.endswith("[…]") and ". […]" in short


def _source(language, translation_fr=None):
    from app.services.retrieval import SearchResult
    return SearchResult(
        chunk_id=1, article_id=1, document_id=1, document_title="Code pénal", document_type="code",
        domain="penal", reference_number=None, publication_date=None, article_number="Article 260",
        content="Est puni de l'emprisonnement à vie…", language=language, source_url=None, score=1.0,
        translation_fr=translation_fr,
    )


def test_arabic_question_on_french_only_code_is_answered_in_french():
    # Codes disponibles seulement en français : la réponse reste en français (fidèle au texte).
    assert rag.french_only_sources("ar", [_source("fr"), _source("fr")])
    assert rag.french_only_sources("ar", [_source("fr"), _source("ar", translation_fr="Article…")])
    assert not rag.french_only_sources("ar", [_source("ar")])           # Constitution arabe
    assert not rag.french_only_sources("ar", [_source("fr"), _source("ar")])
    assert not rag.french_only_sources("fr", [_source("fr")])


def test_generation_in_french_and_refusal_in_arabic(monkeypatch):
    ctx = rag.RagContext("ما هي عقوبة السرقة؟", "ar", "ar", "semantic", [_source("fr")], True, 0.0, 0)
    refusal = "Les textes fournis ne permettent pas de répondre à cette question."
    calls = []

    def chat_factory(*answers):
        replies = iter(answers)

        def fake_chat(system, user, **kwargs):
            calls.append((system, user))
            if system == rag.QUESTION_TRANSLATION_PROMPT:
                return "Quelle est la peine du vol ?"
            return next(replies)
        return fake_chat

    # Réponse en français ; le modèle reçoit la question arabe ET sa traduction (lexique transmis).
    monkeypatch.setattr(rag.llm, "chat", chat_factory("La peine est l'emprisonnement à vie [1]."))
    out = rag.Generation()
    list(rag.generate(ctx, out, stream=False))
    assert out.french_only and out.language == "fr" and len(calls) == 2
    assert "السرقة = vol" in calls[0][1]
    assert calls[1][0] == rag.system_prompt("fr", ctx.sources)
    assert "ما هي عقوبة السرقة؟" in calls[1][1] and "(traduction : Quelle est la peine du vol ?)" in calls[1][1]

    # Refus : nouvel essai avec la seule question française, qui répond.
    calls.clear()
    monkeypatch.setattr(rag.llm, "chat", chat_factory(refusal, "La peine est de cinq ans [1]."))
    out = rag.Generation()
    list(rag.generate(ctx, out, stream=False))
    assert "ما هي" not in calls[2][1] and "Quelle est la peine du vol ?" in calls[2][1]
    assert out.answer == "La peine est de cinq ans [1]." and out.french_only

    # Refus confirmé : phrase de refus en arabe.
    calls.clear()
    monkeypatch.setattr(rag.llm, "chat", chat_factory(refusal, refusal))
    out = rag.Generation()
    list(rag.generate(ctx, out, stream=False))
    assert out.answer == rag.REFUSAL_AR and not out.french_only and out.language is None


def test_glossary_matches_prefixed_form(monkeypatch):
    seen = {}
    monkeypatch.setattr(rag.llm, "chat", lambda s, u, **k: seen.setdefault("user", u) and "Quel est le taux ?")
    rag.french_question("ما هي النسبة العامة للأداء على القيمة المضافة؟")
    assert "الأداء على القيمة المضافة = taxe sur la valeur ajoutée" in seen["user"]


def test_echoed_source_block_is_removed():
    answer = "Le taux général est de 19% [1].\n\n[1] Code de la taxe sur la valeur ajoutée – Article 7 (Loi n° 88-61)"
    assert rag.strip_source_echo(answer) == "Le taux général est de 19% [1]."
    assert rag.strip_source_echo("Le préavis est d'un mois [1].") == "Le préavis est d'un mois [1]."


def test_unusable_question_translation_keeps_arabic_question(monkeypatch):
    question = "ما هي عقوبة السرقة؟"
    monkeypatch.setattr(rag.llm, "chat", lambda s, u, **k: "عقوبة السرقة")       # pas traduite
    assert rag.french_question(question) == question
    monkeypatch.setattr(rag.llm, "chat", lambda s, u, **k: "« Quelle est la peine prévue pour le vol ? »")
    assert rag.french_question(question) == "Quelle est la peine prévue pour le vol ?"


def test_refusal_appended_to_short_real_answer_is_removed():
    answer = ("La peine pour le vol est de cinq ans d'emprisonnement et de cent vingt dinars d'amende, "
              "sauf dans les cas de l'article 260. Les textes fournis ne permettent pas de répondre à cette question.")
    assert "ne permettent pas" not in rag.strip_partial_refusal(answer)
    refusal = "Les textes fournis ne permettent pas de répondre à cette question."
    assert rag.strip_partial_refusal(refusal) == refusal


def test_article_mentioned_in_lowercase_counts_as_citation():
    sources = [_source("fr")]
    assert rag.parse_citations("Dans les cas de l'article 260, la peine est l'emprisonnement à vie.", sources) == {1}
    assert rag.parse_citations("Voir l'article 2600.", sources) == set()


def test_figure_from_uncited_source_attaches_that_source(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(rag, "related_recent_texts", lambda conn, items: [])
    s260, s264 = _source("fr"), _source("fr")
    s264.article_number, s264.content = "Article 264", "La peine est de cinq ans d'emprisonnement et de 120 dinars d'amende."
    s376 = _source("fr")
    s376.article_number, s376.content = "Article 376 bis", "préavis de 10 jours"
    s14 = _source("fr")
    s14.article_number, s14.content = "Article 14 bis", "notifié un mois avant la rupture"

    def run(answer, sources):
        ctx = rag.RagContext("q", "fr", "fr", "semantic", sources, True, 0.0, 0)
        items = [{"index": i} for i in range(1, len(sources) + 1)]
        return rag.finalize(SimpleNamespace(), ctx, answer, 0, log=False, shown_sources=items)

    result = run("La peine est de cinq ans et de 120 dinars [1].", [s260, s264])
    assert result.unverified_figures == [] and [i["cited"] for i in result.sources] == [True, True]
    # « un mois » au lieu de 10 jours reste signalé même si un autre article dit « un mois ».
    result = run("Le préavis est d'un mois [1].", [s376, s14])
    assert result.unverified_figures == ["1"]
