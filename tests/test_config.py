from sqlalchemy import make_url

from app.config import Settings


def test_a_separate_password_is_added_to_the_database_address():
    password = "p@ss/w:rd#1"
    settings = Settings(
        database_url="postgresql+asyncpg://me@db:5432/x", database_password=password
    )
    url = make_url(settings.database_url)
    assert (url.password, url.host, url.database) == (password, "db", "x")
