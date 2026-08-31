from govhub.core.config import postgres_url


def test_postgres_url_removes_sqlalchemy_driver_for_raw_psycopg(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://govhub:govhub@localhost:5432/gov_hub",
    )

    assert postgres_url() == "postgresql://govhub:govhub@localhost:5432/gov_hub"


def test_postgres_url_preserves_standard_postgresql_url(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://govhub:govhub@localhost:5432/gov_hub",
    )

    assert postgres_url() == "postgresql://govhub:govhub@localhost:5432/gov_hub"
