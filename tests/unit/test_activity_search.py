from sqlalchemy.dialects import postgresql

from src.activities.listing import search_condition


def _sql(search: str) -> str:
    compiled = search_condition(search).compile(dialect=postgresql.dialect())
    return str(compiled)


def test_search_matches_title_or_city() -> None:
    sql = _sql("noi")
    assert "activities.title" in sql
    assert "activities.city" in sql
    assert " OR " in sql


def test_search_escapes_like_wildcards() -> None:
    compiled = search_condition("50%").compile(dialect=postgresql.dialect())
    values = [str(value) for value in compiled.params.values()]
    assert all("50/%" in value for value in values)
