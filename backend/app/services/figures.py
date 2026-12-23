"""
Contrôle des chiffres d'une réponse (garde-fou contre les hallucinations, section 15).

Le petit modèle peut se tromper de chiffre en traduisant une source (ex. « ثلاثة أشهر »
— trois mois — alors que l'article dit « 30 jours »). Chaque nombre de la réponse
(durée, montant, âge, pourcentage), en chiffres ou en lettres, en français ou en arabe,
doit figurer dans les sources ; sinon il est signalé à l'utilisateur.

Ne sont pas contrôlés : les renvois [n], les numéros d'articles (« article 260 »,
« الفصل 90 »), les références de textes (« loi n° 2025-9 », « عدد 9 لسنة 2025 »),
les années et le nombre « un / واحد » (trop ambigu : article indéfini).
"""

from __future__ import annotations

import re

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# Nombres en lettres (le plus long d'abord pour « quinze » avant « cinq », « خمسة عشر » avant « خمسة »)
WORDS = {
    # français
    "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
    "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20,
    "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60, "cent": 100, "cents": 100, "mille": 1000,
    # arabe (masculin / féminin, cas direct / indirect)
    "اثنان": 2, "اثنين": 2, "اثنتان": 2, "اثنتين": 2, "ثلاثة": 3, "ثلاث": 3, "أربعة": 4, "أربع": 4,
    "خمسة": 5, "خمس": 5, "ستة": 6, "ست": 6, "سبعة": 7, "سبع": 7, "ثمانية": 8, "ثماني": 8, "تسعة": 9, "تسع": 9,
    "عشرة": 10, "عشر": 10, "عشرون": 20, "عشرين": 20, "ثلاثون": 30, "ثلاثين": 30, "أربعون": 40, "أربعين": 40,
    "خمسون": 50, "خمسين": 50, "ستون": 60, "ستين": 60, "مائة": 100, "مئة": 100, "مائتي": 200, "ثلاثمائة": 300,
    "ألف": 1000, "آلاف": 1000,
}
COMPOUNDS = {
    "خمسة عشر": 15, "خمس عشرة": 15, "اثنا عشر": 12, "اثني عشر": 12, "ثلاثة عشر": 13, "أربعة عشر": 14,
    "dix mille": 10000, "عشرة آلاف": 10000, "cent vingt": 120, "مائة وعشرين": 120, "trois cents": 300,
}
# Duel arabe : « شهرين » (deux mois), « سنتين », « يومين » = 2
DUAL_RE = re.compile(r"(?:شهر|سنت|يوم|أسبوع|عام)ين\b")

IGNORED_CONTEXT_RE = re.compile(
    r"\[\s*\d+(?:\s*[,،\-–]\s*\d+)*\s*\]"                                 # renvois [1], [1, 2]
    # numéros d'articles et références, y compris les listes « articles 79 et 82 », « مادتي 79 و82 »
    r"|(?:articles?|art\.|فصل|فصول|فصلين|مادة|مادتي|مادتين|مواد|قاعدة|n\s*°|عدد|لسنة|سنة)\s*\d+(?:[-–/]\d+)?"
    r"(?:\s*(?:bis|ter|مكرر))?(?:\s*(?:,|،|et|à|و|إلى)\s*\d+(?:[-–]\d+)?(?:\s*(?:bis|ter|مكرر))?)*"
    r"|\b\d{1,2}(?:er)?\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre"
    r"|جانفي|فيفري|مارس|أفريل|ماي|جوان|جويلية|أوت|سبتمبر|أكتوبر|نوفمبر|ديسمبر)\b"   # jour d'une date
    r"|\b(?:19|20)\d{2}\b"                                                # années
    r"|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b",                              # dates
    re.IGNORECASE,
)
NUMBER_RE = re.compile(r"\d+(?:[  .]\d{3})*(?:[.,]\d+)?")
WORD_RE = re.compile(r"[\w؀-ۿ]+")
# Durée d'une unité écrite en lettres (« d'un mois », « une année », « شهر واحد ») : valeur 1.
# Sans elle, « Le préavis est d'un mois » (au lieu de 10 jours) n'était pas signalé.
ONE_UNIT_RE = re.compile(
    r"\b(?:d['’])?(?:un|une)\s+(?:seule?\s+)?(?:mois|an|année|jour|semaine|heure)\b"
    r"|(?:شهر|سنة|يوم|أسبوع|ساعة|عام)\s+واحد(?:ة)?"
)


def _normalize(text: str) -> str:
    text = text.translate(ARABIC_DIGITS).replace("ـ", "")            # chiffres arabes, tatweel
    text = re.sub(r"[ً-ْ]", "", text)                          # voyelles brèves
    text = re.sub(r"\b(?:ال|بال|وال|لل)(?=[؀-ۿ])", "", text)  # article défini
    return text.lower()


def numbers_in(text: str) -> set[float]:
    """Valeurs numériques mentionnées dans un texte (chiffres et lettres, FR et AR)."""
    text = IGNORED_CONTEXT_RE.sub(" ", _normalize(text))
    values: set[float] = set()
    for raw in NUMBER_RE.findall(text):
        values.add(float(re.sub(r"[  .](?=\d{3}\b)", "", raw).replace(",", ".")))
    for phrase, value in COMPOUNDS.items():
        if phrase in text:
            values.add(value)
            text = text.replace(phrase, " ")
    values.update(2 for _ in DUAL_RE.findall(text))
    if ONE_UNIT_RE.search(text):
        values.add(1)
    for word in WORD_RE.findall(text):
        # « بثلاثة », « وخمسة » : préfixes arabes collés au nombre
        for candidate in (word, word[1:] if word[:1] in "بولف" else None):
            if candidate in WORDS:
                values.add(WORDS[candidate])
                break
    return values


def unverified_figures(answer: str, source_texts: list[str]) -> list[str]:
    """Nombres de la réponse absents de toutes les sources (liste vide = tout est vérifié)."""
    found = set().union(*(numbers_in(text) for text in source_texts)) if source_texts else set()
    missing = sorted(numbers_in(answer) - found)
    return [str(int(n)) if n == int(n) else str(n) for n in missing]
