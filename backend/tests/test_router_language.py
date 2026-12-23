"""
AI Router (choix RAG / Text-to-SQL) et détection de langue, sur des
questions françaises et arabes. Seules les règles sont testées ici
(sans LLM) : elles doivent trancher les cas courants.
"""

import pytest

from app.services.language import detect_language
from app.services.router import route_by_rules
from app.services.text_to_sql import question_hints, repair_year_filter

ROUTING = [
    ("Combien de textes relatifs au travail ont été publiés entre 2020 et 2025 ?", "text_to_sql"),
    ("Combien de lois relatives au travail ont été publiées entre 2020 et 2025 ?", "text_to_sql"),
    ("Liste des décrets publiés en 2023 dans le domaine de la santé", "text_to_sql"),
    ("Nombre de lois par année depuis 2015", "text_to_sql"),
    ("Quelles lois organiques ont été adoptées en 2019 ?", "text_to_sql"),
    ("Combien d'articles contient le Code pénal ?", "text_to_sql"),
    ("Quelle est la loi la plus récente sur la TVA ?", "text_to_sql"),
    ("كم عدد القوانين الصادرة سنة 2022؟", "text_to_sql"),
    ("Quels sont les droits prévus par le Code du travail concernant le préavis de licenciement ?", "rag"),
    ("Combien de jours de congé annuel a un salarié ?", "rag"),
    ("Que prévoit la Constitution sur la liberté d'expression ?", "rag"),
    ("Quelle est la peine pour le vol ?", "rag"),
    ("Qu'est-ce que la TVA ?", "rag"),
    ("Que dit la loi sur le harcèlement au travail ?", "rag"),
    ("ما هي حقوق العامل في حالة الطرد؟", "rag"),
    ("ماذا ينص الدستور حول حرية المعتقد؟", "rag"),
]


@pytest.mark.parametrize("question,engine", ROUTING)
def test_router_rules(question, engine):
    decision = route_by_rules(question)
    assert decision is not None and decision.engine == engine, decision


@pytest.mark.parametrize(
    "question,expected",
    [
        ("Combien de décrets en 2023 ?", "EXTRACT(YEAR FROM publication_date) = 2023"),
        ("كم عدد الأوامر الحكومية الصادرة سنة 2016؟", "EXTRACT(YEAR FROM publication_date) = 2016"),
        ("Lois publiées entre 2020 et 2025", "BETWEEN '2020-01-01' AND '2025-12-31'"),
        ("القوانين الصادرة بين 2015 و2020", "BETWEEN '2015-01-01' AND '2020-12-31'"),
    ],
)
def test_year_hints_for_text_to_sql(question, expected):
    assert expected in " ".join(question_hints(question))


def test_year_filter_is_repaired_only_without_a_precise_day():
    wrong = "SELECT count(*) FROM legal_document WHERE publication_date = '2011-01-01'"
    fixed = repair_year_filter(wrong, "Combien de décrets-lois en 2011 ?")
    assert "EXTRACT(YEAR FROM publication_date) = 2011" in fixed
    assert repair_year_filter(wrong, "ما هو عدد النصوص المنشورة سنة 2011؟") == fixed
    # Un jour précis dans la question : le filtre est conservé tel quel
    assert repair_year_filter(wrong, "Textes publiés le 1er janvier 2011 ?") == wrong
    # Une autre année que celle de la question n'est pas touchée
    assert repair_year_filter(wrong, "Combien de lois en 2015 ?") == wrong


def test_no_hint_without_year():
    assert question_hints("Combien de codes dans le corpus ?") == []


@pytest.mark.parametrize(
    "text,language",
    [
        ("Quelle est la durée du préavis ?", "fr"),
        ("ما هي مدة الإعلام بالطرد؟", "ar"),
        ("Article 14 du Code du travail", "fr"),
        ("الفصل 14 من مجلة الشغل", "ar"),
        ("كم عدد القوانين الصادرة سنة 2022؟", "ar"),
    ],
)
def test_detect_language(text, language):
    assert detect_language(text) == language


def test_decree_law_hint():
    hints = " ".join(question_hints("كم عدد المراسيم الصادرة سنة 2022؟"))
    assert "decret_loi" in hints and "= 2022" in hints
    assert "decret_loi" in " ".join(question_hints("Combien de décrets-lois en 2011 ?"))
    assert "decret_loi" not in " ".join(question_hints("Combien de décrets ont été publiés en 2023 ?"))
