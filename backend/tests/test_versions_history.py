"""
Mise à jour des réponses : versions d'articles, historique, textes
modificatifs du JORT, recherche par numéro d'article, abréviations.
"""

import importlib.util
import sys
from pathlib import Path

import psycopg
import pytest

from app.api.documents import article_number_pattern
from app.core.config import settings
from app.services.history import parse_annotations
from app.services.retrieval import SearchResult, expand_abbreviations

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- historique
def test_annotations_simple():
    events = parse_annotations("(Modifié par la loi n° 94-29 du 21 février 1994).- Le préavis ...")
    assert events == [{"date": "1994-02-21", "year": 1994, "action": "modifié", "reference": "Loi n° 94-29"}]


def test_annotations_chained_and_actions():
    content = ("Ajouté par la loi n° 2004-73 du 2 août 2004 et modifié par la loi organique n° 2017-58 "
               "du 11 août 2017 – Est puni de deux ans ...")
    events = parse_annotations(content)
    assert [(e["action"], e["reference"], e["year"]) for e in events] == [
        ("ajouté", "Loi n° 2004-73", 2004),
        ("modifié", "Loi organique n° 2017-58", 2017),
    ]


def test_annotations_only_in_header():
    """Une loi citée dans le corps de l'article n'est pas une modification de l'article."""
    assert parse_annotations("Le salarié bénéficie des dispositions de la loi n° 96-62 du 15 juillet 1996.") == []


# ---------------------------------------------------------------- recherche
@pytest.mark.parametrize("typed,matches,rejects", [
    ("6-4", "Article 6-4", "Article 64"),
    ("64", "Article 64", "Article 6-4"),
    ("14 bis", "Article 14 bis", "Article 14 ter"),
    ("14", "Article 14", "Article 140"),
])
def test_article_number_pattern(typed, matches, rejects):
    import re
    pattern = re.compile(article_number_pattern(typed), re.IGNORECASE)
    assert pattern.search(matches)
    assert not pattern.search(rejects)


def test_abbreviations_are_expanded():
    assert "contrat de travail à durée déterminée" in expand_abbreviations("Dans quels cas peut-on conclure un CDD ?")
    assert expand_abbreviations("Quelle est la peine pour le vol ?") == "Quelle est la peine pour le vol ?"


def test_version_label():
    from datetime import date
    base = dict(chunk_id=1, article_id=1, document_id=1, document_title="Code du travail", document_type="code",
                domain="social", reference_number="Loi n° 66-27", publication_date=None, article_number="Article 6-4",
                content="...", language="ar", source_url=None, score=1.0)
    assert SearchResult(**base).version_label == "texte consolidé du code"
    recent = SearchResult(**base, valid_from=date(2025, 5, 23), amended_by_reference="Loi n° 2025-9")
    assert recent.version_label == "version en vigueur depuis le 23/05/2025, issue de la Loi n° 2025-9"


# ---------------------------------------------------------------- texte du JORT
def test_jort_amendment_structure():
    module = load_script("01d_extract_jort_amendment")
    lines = [
        "الفصل الأول ـ تلغى أحكام الفصول 6-2 و6-3 من مجلة الشغل وتعوض بما يلي:",
        "الفصل 6-3 (جديد): يجوز التنصيص في عقد الشغل على فترة تجربة",
        "لا تتجاوز مدتها ستة أشهر.",
        "الفصل 30 مكرر: يمنع إبرام عقود إسداء خدمات.",
        "الباب الثاني",
        "عــدد 61 الرائد الرسمي للجمهورية التونسية –– 23 ماي 2025 صفحـة 1675",
        "الفصل 4 ـ يلغى الفصلان 28 و29.",
    ]
    law, code = module.structure(lines)
    assert [a["article_number"] for a in law] == ["Article premier", "Article 4"]
    assert [a["article_number"] for a in code] == ["Article 6-3", "Article 30 bis"]
    assert code[0]["content"] == "يجوز التنصيص في عقد الشغل على فترة تجربة لا تتجاوز مدتها ستة أشهر."


# ---------------------------------------------------------------- base réelle
try:
    psycopg.connect(settings.conninfo, connect_timeout=3).close()
    DB = True
except psycopg.OperationalError:
    DB = False


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_only_one_current_version_per_article():
    with psycopg.connect(settings.conninfo) as conn:
        duplicates = conn.execute(
            "SELECT document_id, article_number, count(*) FROM legal_article WHERE valid_to IS NULL "
            "GROUP BY document_id, article_number HAVING count(*) > 1"
        ).fetchall()
    assert duplicates == []


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_law_2025_9_replaced_old_cdd_article():
    with psycopg.connect(settings.conninfo) as conn:
        rows = conn.execute(
            "SELECT a.valid_from, a.valid_to, a.language FROM legal_article a JOIN legal_document d ON d.id = a.document_id "
            "WHERE d.source_url = 'https://lois.tn/code/travail' AND a.article_number = 'Article 6-4' ORDER BY a.id"
        ).fetchall()
    if len(rows) < 2:
        pytest.skip("Loi n° 2025-9 non chargée (scripts/07_load_amendment.py)")
    old, new = rows[0], rows[-1]
    assert str(old[1]) == "2025-05-23" and new[1] is None and str(new[0]) == "2025-05-23" and new[2] == "ar"


def test_recent_versions_are_marked_and_rules_are_conditional():
    from datetime import date
    from app.services.rag import build_prompt, system_prompt
    base = dict(chunk_id=1, document_id=1, document_title="Code du travail", document_type="code",
                domain="social", reference_number="Loi n° 66-27", publication_date=None,
                content="...", language="fr", source_url=None, score=1.0)
    old = SearchResult(**base, article_id=1, article_number="Article 14")
    new = SearchResult(**base, article_id=2, article_number="Article 6-4",
                       valid_from=date(2025, 5, 23), amended_by_reference="Loi n° 2025-9")
    transitional = SearchResult(**base, article_id=3, article_number="Article 7",
                                article_note="disposition transitoire : situations antérieures")
    # L'ordre de pertinence est conservé (un article récent moins pertinent ne passe pas devant)
    prompt = build_prompt("CDD ?", [old, new])
    assert prompt.index("[1] Code du travail – Article 14") < prompt.index("[2] règle en vigueur")
    assert "règle en vigueur" not in system_prompt("fr", [old])
    assert "règle en vigueur" in system_prompt("fr", [old, new])
    assert "disposition transitoire" not in system_prompt("fr", [old, new])
    assert "disposition transitoire" in system_prompt("fr", [old, transitional])


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_history_without_known_original_has_no_origin():
    from app.services.history import article_history
    with psycopg.connect(settings.conninfo) as conn:
        row = conn.execute(
            "SELECT a.id FROM legal_article a JOIN legal_document d ON d.id = a.document_id "
            "WHERE d.source_url = 'https://lois.tn/code/travail' AND a.article_number = 'Article 6-3' "
            "AND a.valid_to IS NULL"
        ).fetchone()
        if row is None:
            pytest.skip("Loi n° 2025-9 non chargée (scripts/07_load_amendment.py)")
        events = article_history(conn, row[0])
    assert [e["action"] for e in events] == ["remplacé"]
    assert events[0]["reference"] == "Loi n° 2025-9" and events[0]["current"] is True


# ---------------------------------------------------------------- textes récents
def test_inverted_reference_and_numeric_date():
    events = parse_annotations("(Ajouté Art 33-1 LF 2010-58 du 17/12/2010, supprimé par décret-loi n°28-2011 "
                               "du 18/04/2011 portant des mesures fiscales) - Texte")
    assert events == [{"date": "2011-04-18", "year": 2011, "action": "abrogé", "reference": "Décret-loi n° 2011-28"}]


def test_title_articles():
    from app.services.recent import title_articles
    assert title_articles("Décret-loi n° 2021-11, portant modification de l’article 445 du code du travail") == {"445"}
    assert title_articles("Loi portant modification des articles 12, 13 et 96 bis du code pénal") == {"12", "13", "96"}
    assert title_articles("قانون يتعلق بتنقيح الفصلين 96 و 98 من المجلة الجزائية") == {"96", "98"}
    assert title_articles("قانون عدد 14 لسنة 2025 يتعلق بتنقيح بعض أحكام المجلة الجزائية") == set()


def test_mentioned_dates_reads_whole_article():
    from datetime import date
    from app.services.recent import mentioned_dates
    content = "1) Le taux est de 19 %. 2) (Modifié par la loi n° 2018-56 du 27 décembre 2018) ... LF 2022-79 ..."
    assert max(mentioned_dates(content)) == date(2022, 12, 31)


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_arabic_title_amending_penal_code_is_linked():
    with psycopg.connect(settings.conninfo) as conn:
        row = conn.execute(
            "SELECT r.reference_type FROM legal_reference r "
            "JOIN legal_document s ON s.id = r.source_document_id JOIN legal_document t ON t.id = r.target_document_id "
            "WHERE s.title LIKE 'قانون عدد 14 لسنة 2025%%' AND t.title = 'Code pénal'"
        ).fetchone()
    if row is None:
        pytest.skip("Loi n° 14 de 2025 absente du corpus")
    assert row[0] == "modifie"


def test_private_use_characters_are_cleaned():
    from app.services.text_cleaning import clean_text
    assert clean_text("لمدة غير معينة") == "لمدّة غير معيّنة"
    assert clean_text("يعتبر") == "يُعتبر"
    assert clean_text(" la non") == "• la non"


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_no_private_use_characters_in_corpus():
    with psycopg.connect(settings.conninfo) as conn:
        count = conn.execute("SELECT count(*) FROM legal_article WHERE content ~ '[-]'").fetchone()[0]
    assert count == 0


@pytest.mark.skipif(not DB, reason="PostgreSQL non joignable")
def test_previous_version_is_the_replaced_rule():
    from app.services.history import previous_version
    with psycopg.connect(settings.conninfo) as conn:
        row = conn.execute(
            "SELECT a.id FROM legal_article a JOIN legal_document d ON d.id = a.document_id "
            "WHERE d.source_url = 'https://lois.tn/code/travail' AND a.article_number = 'Article 6-4' "
            "AND a.valid_to IS NULL AND a.previous_version_id IS NOT NULL"
        ).fetchone()
        if row is None:
            pytest.skip("Loi n° 2025-9 non chargée (scripts/07_load_amendment.py)")
        old = previous_version(conn, row[0])
    assert old["replaced_on"] == "2025-05-23" and old["replaced_by"] == "Loi n° 2025-9"
    assert old["language"] == "fr" and "Ajouté par la loi n° 96-62" in old["content"]


# ---------------------------------------------------------------- traduction indicative
def test_translation_is_indexed_as_extra_french_chunks():
    from app.services.indexing import build_chunks, make_splitter
    article = (7, "Article 6-3", "يجوز التنصيص في عقد الشغل على فترة تجربة.", "Code du travail", "ar",
               None, 1, "Loi n° 2025-9", "Le contrat de travail peut prévoir une période d'essai.")
    chunks = build_chunks([article], make_splitter(500, 0))
    assert [(c["language"], c["metadata"].get("translation", False)) for c in chunks] == [("ar", False), ("fr", True)]
    assert chunks[1]["content"].startswith("Le contrat de travail")


def test_french_answer_uses_translation_of_arabic_source():
    from datetime import date
    from app.services.rag import build_prompt
    base = dict(chunk_id=1, article_id=2, document_id=1, document_title="Code du travail", document_type="code",
                domain="social", reference_number="Loi n° 66-27", publication_date=None, article_number="Article 6-3",
                content="يجوز التنصيص في عقد الشغل على فترة تجربة", language="ar", source_url=None, score=1.0,
                valid_from=date(2025, 5, 23), amended_by_reference="Loi n° 2025-9",
                translation_fr="Le contrat de travail peut prévoir une période d'essai")
    source = SearchResult(**base)
    assert "période d'essai" in build_prompt("Période d'essai ?", [source], "fr")
    assert "traduction indicative" in build_prompt("Période d'essai ?", [source], "fr")
    assert "فترة تجربة" in build_prompt("فترة التجربة؟", [source], "ar")
    assert "période d'essai" not in build_prompt("فترة التجربة؟", [source], "ar")


def test_amendment_json_has_complete_translation():
    import json
    data = json.loads((SCRIPTS.parent.parent / "data/raw/amendments/loi_2025_9.json").read_text(encoding="utf-8"))
    for article in data["articles"] + data["code_articles"]:
        text = article.get("content_fr", "")
        assert text and not any("؀" <= ch <= "ۿ" for ch in text), article["article_number"]
    six_three = next(a for a in data["code_articles"] if a["article_number"] == "Article 6-3")
    assert "six mois, renouvelable une seule fois" in six_three["content_fr"]


def test_arabic_reference_and_recent_header():
    from datetime import date
    from app.services.rag import arabic_reference, build_prompt
    assert arabic_reference("Loi n° 2025-9") == "القانون عدد 9 لسنة 2025"
    source = SearchResult(chunk_id=1, article_id=2, document_id=1, document_title="Code du travail",
                          document_type="code", domain="social", reference_number="Loi n° 66-27",
                          publication_date=None, article_number="Article 6-3", content="...", language="ar",
                          source_url=None, score=1.0, valid_from=date(2025, 5, 23), amended_by_reference="Loi n° 2025-9")
    prompt_ar = build_prompt("؟", [source], "ar")
    assert "القانون عدد 9 لسنة 2025" in prompt_ar and "66-27" not in prompt_ar
    assert "66-27" not in build_prompt("?", [source], "fr")


def test_partial_refusal_is_removed_and_overlap_citation():
    from app.services.rag import cited_by_overlap, strip_partial_refusal
    long_answer = "Un contrat à durée déterminée peut être conclu dans les cas suivants. " * 5
    assert strip_partial_refusal(long_answer + "Les textes fournis ne permettent pas de répondre à cette question.") \
        == long_answer.strip()
    short = "Les textes fournis ne permettent pas de répondre à cette question."
    assert strip_partial_refusal(short) == short
    source = SearchResult(chunk_id=1, article_id=2, document_id=1, document_title="Code du travail", document_type="code",
                          domain="social", reference_number=None, publication_date=None, article_number="Article 6-4",
                          content="نص", language="ar", source_url=None, score=1.0,
                          translation_fr="Le remplacement provisoire d'un salarié permanent absent ou dont le contrat de travail est suspendu.")
    other = SearchResult(chunk_id=2, article_id=3, document_id=1, document_title="Code du travail", document_type="code",
                         domain="social", reference_number=None, publication_date=None, article_number="Article 14",
                         content="Le contrat prend fin par l'accord des parties.", language="fr", source_url=None, score=0.5)
    answer = "- Le remplacement provisoire d'un salarié absent ou dont le contrat de travail est suspendu."
    assert cited_by_overlap(answer, [source, other]) == {1}
    assert cited_by_overlap("Oui.", [source, other]) == set()


def test_refusal_variant_is_removed():
    from app.services.rag import strip_partial_refusal
    body = "Le vol simple est puni de cinq ans d'emprisonnement et de cent vingt dinars d'amende [1]. " * 4
    tail = "Les textes fournis ne permettent pas de répondre à cette question de manière plus générale sans préciser les circonstances."
    assert strip_partial_refusal(body + "\n\n" + tail) == body.strip()


def test_articles_are_listed_in_reading_order():
    from app.api.documents import article_sort_key
    numbers = ["Article 30 bis", "Article 6-4", "Article premier", "Article 30", "Article 6-2", "Article 31",
               "Article 30 sexies", "Article 5 bis", "Article 6"]
    assert sorted(numbers, key=article_sort_key) == [
        "Article premier", "Article 5 bis", "Article 6", "Article 6-2", "Article 6-4",
        "Article 30", "Article 30 bis", "Article 30 sexies", "Article 31"]


def test_paragraph_note_is_in_french():
    from app.services.amendments import paragraph_note
    assert paragraph_note("الفقرة الأولى", "Loi n° 2025-9").startswith("Premier alinéa remplacé par la Loi n° 2025-9")
    assert paragraph_note(None, "Loi n° 2025-9") is None
