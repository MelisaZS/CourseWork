
"""Shared pytest fixtures for test isolation."""

import pytest

import config


@pytest.fixture(autouse=True)
def isolate_database(tmp_path_factory, monkeypatch):
    """Use a separate temporary database for every test."""
    db_dir = tmp_path_factory.mktemp("db_isolation")
    monkeypatch.setattr(
        config,
        "DB_PATH",
        db_dir / "company.db",
    )


def make_pdf(password=None):
    """Bytes of a small real PDF (one blank page), optionally password-protected."""
    from io import BytesIO

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    if password is not None:
        writer.encrypt(password)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.fixture
def pdf_bytes():
    """A valid PDF file as bytes, for upload tests."""
    return make_pdf()


@pytest.fixture
def pdf_factory():
    """make_pdf itself, for tests that need a password-protected PDF: pdf_factory(password="x")."""
    return make_pdf


@pytest.fixture(autouse=True)
def no_web_retry_wait(monkeypatch):
    """A failed web search is tried again after a short wait; tests do not wait."""
    monkeypatch.setattr("agent.web_search.RETRY_WAIT_SECONDS", 0)
