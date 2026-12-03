
"""Tests for Week 4 accuracy evaluation."""

from eval.recall_at_k import evaluate as evaluate_recall
from eval.recall_at_k import load_questions as load_retrieval
from eval.sql_accuracy import (
    evaluate_sql,
    load_sql_questions,
    normalize_rows,
)


def test_retrieval_dataset_has_20_questions():
    questions = load_retrieval()

    assert len(questions) == 20
    assert all("expected_page" in item for item in questions)
    assert all(item["source"] for item in questions)


def test_sql_dataset_has_15_questions():
    questions = load_sql_questions()

    assert len(questions) == 15
    assert all(item["reference_sql"] for item in questions)


def test_recall_at_three():
    questions = [
        {
            "id": 1,
            "question": "Soru A",
            "source": "example.pdf",
            "expected_page": 3,
        },
        {
            "id": 2,
            "question": "Soru B",
            "source": "example.pdf",
            "expected_page": 9,
        },
    ]

    def fake_search(question, top_k):
        assert top_k == 3

        if question == "Soru A":
            return [
                {
                    "source": "example.pdf",
                    "page": 2,
                    "score": 0.95,
                },
                {
                    "source": "example.pdf",
                    "page": 3,
                    "score": 0.90,
                },
            ]

        return [
            {
                "source": "example.pdf",
                "page": 1,
                "score": 0.90,
            }
        ]

    result = evaluate_recall(
        questions,
        search_fn=fake_search,
    )

    assert result["correct"] == 1
    assert result["total"] == 2
    assert result["accuracy"] == 50.0
    assert result["details"][0]["rank"] == 2
    assert result["details"][1]["hit"] is False


def test_sql_accuracy_with_matching_result():
    questions = [
        {
            "id": 1,
            "question": "Kaç müşteri var?",
            "reference_sql": "SELECT COUNT(*) FROM customers",
        }
    ]

    def fake_oracle(sql):
        assert sql == "SELECT COUNT(*) FROM customers"
        return {
            "columns": ["count"],
            "rows": [[200]],
        }

    def fake_answer(question):
        return {
            "answer": "Sonuç: 200",
            "sql": "SELECT COUNT(id) FROM customers",
            "columns": ["total"],
            "rows": [[200]],
        }

    result = evaluate_sql(
        questions,
        answer_fn=fake_answer,
        oracle_fn=fake_oracle,
    )

    assert result["correct"] == 1
    assert result["accuracy"] == 100.0


def test_sql_accuracy_detects_wrong_result():
    questions = [
        {
            "id": 1,
            "question": "Kaç müşteri var?",
            "reference_sql": "SELECT COUNT(*) FROM customers",
        }
    ]

    result = evaluate_sql(
        questions,
        answer_fn=lambda question: {
            "answer": "Sonuç: 100",
            "sql": "SELECT 100",
            "rows": [[100]],
        },
        oracle_fn=lambda sql: {
            "columns": ["count"],
            "rows": [[200]],
        },
    )

    assert result["correct"] == 0
    assert result["accuracy"] == 0.0


def test_unordered_result_comparison():
    first = [[1, "A"], [2, "B"]]
    second = [[2, "B"], [1, "A"]]

    assert normalize_rows(first) == normalize_rows(second)
    assert normalize_rows(first, ordered=True) != normalize_rows(
        second,
        ordered=True,
    )
