
"""Tests for Week 4 performance measurements and quality report."""

import pytest

from app import app
from eval.performance import (
    percentile_95,
    report_rows,
    validate_answer,
)


def test_percentile_95():
    values = list(range(1, 11))

    assert percentile_95(values) == pytest.approx(9.55)


def test_percentile_95_empty():
    assert percentile_95([]) is None


def test_valid_database_answer():
    result = {
        "answer": "Sonuç: 20",
        "sql": "SELECT COUNT(*) FROM suppliers;",
        "columns": ["count"],
        "rows": [[20]],
    }

    success, error = validate_answer("db", result)

    assert success is True
    assert error is None


def test_database_answer_without_sql_is_failure():
    result = {
        "answer": "Veritabanı bulunamadı.",
        "sql": "",
        "columns": [],
        "rows": [],
    }

    success, error = validate_answer("db", result)

    assert success is False
    assert error is not None


def test_document_answer_requires_sources():
    result = {
        "answer": "Transformer 2017 yılında geliştirildi.",
        "sources": [],
    }

    success, error = validate_answer("doc", result)

    assert success is False
    assert error is not None


def test_web_answer_requires_sources():
    result = {
        "answer": "Güncel bilgiler bulundu.",
        "sources": [],
    }

    success, error = validate_answer("web", result)

    assert success is False
    assert error is not None


def test_report_rows_contain_required_metrics():
    rows = report_rows()

    metrics = {row["metric"] for row in rows}

    expected = {
        "Recall@3",
        "SQL doğruluğu",
        "Router doğruluğu",
        "Güvenlik testleri",
        "Veritabanı yanıt süresi",
        "Doküman yanıt süresi",
        "Web yanıt süresi",
        "Test sayısı",
        "Ruff",
        "Bandit",
    }

    assert expected.issubset(metrics)

    for row in rows:
        assert "measurement" in row
        assert "value" in row
        assert "target" in row
        assert row["status"] in {
            "Karşılandı",
            "Hedef altında",
            "Ölçülmedi",
        }


def test_report_requires_login():
    app.config.update(TESTING=True)

    with app.test_client() as client:
        response = client.get("/report")

        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


def test_report_page_for_logged_in_user():
    app.config.update(TESTING=True)

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user"] = {
                "id": 1,
                "username": "test_admin",
                "role": "admin",
            }

        response = client.get("/report")

        assert response.status_code == 200

        html = response.get_data(as_text=True)

        assert "ISO/IEC 25010" in html
        assert "Recall@3" in html
        assert "SQL doğruluğu" in html
        assert "Router doğruluğu" in html
        assert "Güvenlik testleri" in html
        assert "Veritabanı yanıt süresi" in html
        assert "Doküman yanıt süresi" in html
        assert "Web yanıt süresi" in html
        assert "Bandit" in html
