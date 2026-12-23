"""
Tests d'intégration sur la vraie base PostgreSQL (ignorés si elle n'est
pas joignable) : seconde protection du Text-to-SQL (rôle en lecture
seule), normalisation arabe, recherche lexicale bilingue.
"""

import psycopg
import pytest

from app.core.config import settings

try:
    psycopg.connect(settings.conninfo, connect_timeout=3).close()
    DB_AVAILABLE = True
except psycopg.OperationalError:
    DB_AVAILABLE = False

pytestmark = pytest.mark.skipif(not DB_AVAILABLE, reason="PostgreSQL non joignable")


@pytest.fixture()
def readonly():
    if not settings.readonly_password:
        pytest.skip("READONLY_PASSWORD absent : lancer scripts/00_setup_database.py")
    with psycopg.connect(settings.readonly_conninfo) as conn:
        yield conn


@pytest.fixture()
def admin():
    with psycopg.connect(settings.conninfo) as conn:
        yield conn


def test_readonly_role_can_read(readonly):
    assert readonly.execute("SELECT count(*) FROM legal_document").fetchone()[0] >= 0


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM legal_document WHERE false",
        "UPDATE legal_document SET title = title WHERE false",
        "INSERT INTO legal_reference (source_document_id, target_document_id, reference_type) VALUES (1, 1, 'x')",
        "CREATE TABLE intrusion (id int)",
        "SELECT count(*) FROM evaluation_log",
        "SELECT count(*) FROM legal_chunk",
    ],
)
def test_readonly_role_cannot_write_or_leave_its_scope(readonly, statement):
    """Même si le validateur applicatif était contourné, PostgreSQL refuse."""
    with pytest.raises(psycopg.Error):
        readonly.execute(statement)


def test_normalize_arabic(admin):
    value = admin.execute("SELECT normalize_arabic('الدّستور حــرّة إسلام مستشفى')").fetchone()[0]
    assert value == "الدستور حره اسلام مستشفي"


def test_arabic_tsvector_matches_without_diacritics(admin):
    matched = admin.execute(
        "SELECT to_tsvector('simple', normalize_arabic('تضمن الدّولة حرّية المعتقد')) "
        "@@ plainto_tsquery('simple', normalize_arabic('حرية'))"
    ).fetchone()[0]
    assert matched
