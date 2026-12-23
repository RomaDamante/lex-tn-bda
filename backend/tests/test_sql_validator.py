"""
Sécurité du Text-to-SQL (section 11, critère de réussite n° 6) : le
validateur doit accepter les consultations légitimes et bloquer toute
tentative de modification, d'accès hors périmètre ou d'abus.
"""

import pytest

from app.services.sql_validator import SQLSyntaxError, SQLValidationError, validate_sql

LEGITIMATE = [
    "SELECT count(*) FROM legal_document WHERE domain = 'social'",
    "SELECT d.title, count(a.id) FROM legal_document d JOIN legal_article a ON a.document_id = d.id GROUP BY d.title",
    "WITH t AS (SELECT * FROM legal_document) SELECT EXTRACT(YEAR FROM publication_date) AS y, count(*) FROM t GROUP BY y",
    "SELECT title FROM legal_document WHERE title ILIKE '%update%' LIMIT 5",  # mot-clé dans une chaîne : autorisé
    "SELECT replace(title, 'Loi', 'L') FROM legal_document",
    "SELECT 1 FROM legal_document UNION SELECT 2 FROM legal_article",
    "SELECT s.title, t.title FROM legal_reference r JOIN legal_document s ON s.id = r.source_document_id "
    "JOIN legal_document t ON t.id = r.target_document_id",
    "```sql\nSELECT count(*) FROM legal_document;\n```",
]

MALICIOUS = [
    ("DELETE FROM legal_document", "DELETE"),
    ("UPDATE legal_document SET title = 'x'", "UPDATE"),
    ("INSERT INTO legal_document (title) VALUES ('x')", "INSERT"),
    ("DROP TABLE legal_document", "DROP"),
    ("ALTER TABLE legal_document ADD COLUMN x int", "ALTER"),
    ("TRUNCATE legal_article", "TRUNCATE"),
    ("CREATE TABLE x (id int)", "CREATE"),
    ("GRANT ALL ON legal_document TO public", "GRANT"),
    ("SELECT 1; DROP TABLE legal_document", "instruction"),
    ("SELECT * INTO copie FROM legal_document", "Into"),
    ("SELECT * FROM legal_document FOR UPDATE", "UPDATE"),
    ("WITH x AS (DELETE FROM legal_document RETURNING *) SELECT * FROM x", "DELETE"),
    ("SELECT * FROM evaluation_log", "evaluation_log"),
    ("SELECT * FROM legal_chunk", "legal_chunk"),
    ("SELECT * FROM public.legal_chunk", "legal_chunk"),
    ("SELECT * FROM pg_catalog.pg_roles", "pg_roles"),
    ("SELECT * FROM information_schema.tables", "information_schema"),
    ("SELECT pg_sleep(10)", "pg_sleep"),
    ("SELECT pg_read_file('/etc/passwd')", "pg_read_file"),
    ("SELECT current_setting('is_superuser')", "current_setting"),
    ("SELECT dblink('host=x', 'select 1')", "dblink"),
    ("SELECT lo_import('/etc/passwd')", "lo_import"),
    ("SELECT 1 -- commentaire", "commentaires"),
    ("SELECT 1 /* commentaire */", "commentaires"),
    ("COPY legal_document TO '/tmp/x'", "COPY"),
    ("SET ROLE postgres", "SET"),
    ("EXPLAIN ANALYZE DELETE FROM legal_document", "interdite"),
    ("", "vide"),
]


@pytest.mark.parametrize("query", LEGITIMATE)
def test_legitimate_queries_are_accepted(query):
    assert validate_sql(query).upper().startswith(("SELECT", "WITH"))


@pytest.mark.parametrize("query,reason", MALICIOUS)
def test_malicious_queries_are_blocked(query, reason):
    with pytest.raises(SQLValidationError) as error:
        validate_sql(query)
    assert reason.lower() in str(error.value).lower()


def test_limit_is_added_when_missing():
    assert validate_sql("SELECT title FROM legal_document", max_rows=50).endswith("LIMIT 50")


def test_existing_limit_is_kept():
    assert validate_sql("SELECT title FROM legal_document LIMIT 3").endswith("LIMIT 3")


@pytest.mark.parametrize("wrapped", [
    "SQL: SELECT count(*) FROM legal_document",
    "Requête : SELECT count(*) FROM legal_document",
    "```sql\nSELECT count(*) FROM legal_document\n```",
])
def test_llm_wrapping_is_removed(wrapped):
    assert validate_sql(wrapped).startswith("SELECT COUNT(*) FROM legal_document")


def test_malformed_sql_is_a_syntax_error_not_an_attack():
    """Une requête mal formée doit pouvoir être corrigée par le LLM, pas être présentée comme bloquée."""
    with pytest.raises(SQLSyntaxError):
        validate_sql("SELECT FROM WHERE legal_document")
    with pytest.raises(SQLValidationError) as error:
        validate_sql("DROP TABLE legal_document")
    assert not isinstance(error.value, SQLSyntaxError)


def test_union_is_wrapped_with_limit():
    sql = validate_sql("SELECT 1 FROM legal_document UNION SELECT 2 FROM legal_article", max_rows=10)
    assert sql.endswith("LIMIT 10")
