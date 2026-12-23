"""Contrôle des chiffres d'une réponse (garde-fou contre les chiffres inventés)."""

from app.services.figures import numbers_in, unverified_figures

ARTICLE_64 = ("a) aura droit à l'occasion de son accouchement, sur production d'un certificat médical, à un congé "
              "de repos de 30 jours. Ce congé peut être prorogé, chaque fois, d'une période de 15 jours")


def test_wrong_figure_is_reported():
    # Cas réel : « trois mois » alors que l'article 64 dit 30 jours
    assert unverified_figures("مدة عطلة الولادة للمرأة العاملة ثلاثة أشهر [1].", [ARTICLE_64]) == ["3"]


def test_correct_figures_in_words_or_digits_across_languages():
    assert unverified_figures("مدة عطلة الولادة 30 يومًا قابلة للتمديد بخمسة عشر يوما [1].", [ARTICLE_64]) == []
    assert unverified_figures("La période d'essai ne dépasse pas six mois [1].", ["لا تتجاوز مدتها ستة أشهر"]) == []
    assert unverified_figures("Amende de 10 000 dinars [1].", ["amende de dix mille dinars"]) == []
    assert unverified_figures("النسبة العامة 19% [1].", ["Le taux est fixé à 19%"]) == []


def test_references_years_and_citations_are_not_checked():
    answer = "Depuis la loi n° 2025-9 du 21 mai 2025, l'article 6-3 fixe la période d'essai à six mois [1, 2]."
    assert unverified_figures(answer, ["six mois"]) == []
    assert unverified_figures("منذ القانون عدد 9 لسنة 2025، الفصل 90 [1].", ["نص"]) == []


def test_arabic_dual_counts_as_two():
    assert 2 in numbers_in("مدة الإعلام شهرين")
    assert unverified_figures("Le préavis est de deux mois [1].", ["Le délai de préavis est d'un mois."]) == ["2"]


def test_article_lists_are_not_checked():
    answer = "الحد الأقصى لمدة العمل الفعلي في الأسبوع هو 48 ساعة، وفقًا للقاعدة العامة في مادتي 79 و82 [1، 2]."
    assert unverified_figures(answer, ["La durée du travail ne peut excéder 48 heures par semaine"]) == []
    assert unverified_figures("Voir les articles 260 à 263 et 264.", ["texte"]) == []


def test_one_unit_duration_in_words_is_checked():
    # « d'un mois » au lieu de « 10 jours » (préavis de grève) doit être signalé.
    source = "Toute décision de grève doit être précédée d'un préavis de 10 jours."
    assert unverified_figures("Le préavis est d'un mois [1].", [source]) == ["1"]
    assert unverified_figures("Le préavis est d'un mois [1].", ["notifié un mois avant la rupture"]) == []
    assert numbers_in("مدة الإعلام شهر واحد") == {1}
    assert numbers_in("une amende et un emprisonnement") == set()
