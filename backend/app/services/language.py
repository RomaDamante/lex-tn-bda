"""
Détection de la langue d'une question (français / arabe).

Les deux langues du projet utilisent des alphabets disjoints : la
proportion de lettres arabes suffit, sans modèle supplémentaire.
"""

from __future__ import annotations

import re

ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
LATIN_LETTER = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")


def detect_language(text: str) -> str:
    """Renvoie 'ar' si la majorité des lettres sont arabes, sinon 'fr'."""
    arabic = len(ARABIC_LETTER.findall(text))
    latin = len(LATIN_LETTER.findall(text))
    return "ar" if arabic > latin else "fr"
