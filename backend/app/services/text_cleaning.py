"""
Nettoyage des caractères de la zone d'usage privé Unicode (U+E000-U+F8FF).

Les PDF du JORT et certaines pages sources utilisent des polices qui codent
des signes courants dans cette zone : le navigateur les affiche comme des
carrés vides (« معي□نة ») et ils faussent la recherche. On les remplace par
le caractère Unicode standard correspondant.
"""

PRIVATE_USE_CHARS = {
    0xE825: "ّ",   # chadda « ّ »  : مدّة، معيّنة (JORT, police arabe)
    0xE821: "ُ",   # damma « ُ »   : يُعتبر، يُعدّ
    0xF0B7: "•",        # puce de la police Symbol (listes du corpus français)
}


def clean_text(text: str) -> str:
    return text.translate(PRIVATE_USE_CHARS)
