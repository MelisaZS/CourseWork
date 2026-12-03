
"""Evaluate SQL accuracy and combine Week 4 accuracy metrics.

Run after annotating the PDF questions and starting Ollama:

    python -m eval.sql_accuracy

Output:
    eval/results.json
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import config
from db.sql_guard import check_sql, run_readonly_query
from eval.recall_at_k import (
    evaluate as evaluate_recall,
)
from eval.recall_at_k import (
    load_questions as load_retrieval_questions,
)
from eval.router_accuracy import (
    check_ollama,
)
from eval.router_accuracy import (
    evaluate as evaluate_router,
)
from eval.router_accuracy import (
    load_questions as load_router_questions,
)

SQL_QUESTIONS_PATH = Path(__file__).with_name("sql_questions.json")
RESULTS_PATH = Path(__file__).with_name("results.json")


def load_sql_questions(path=SQL_QUESTIONS_PATH):
    with open(path, encoding="utf-8") as file:
        questions = json.load(file)

    if len(questions) != 15:
        raise ValueError("SQL accuracy için 15 soru gerekli.")

    for item in questions:
        safe, reason = check_sql(item["reference_sql"])

        if not safe:
            raise ValueError(
                f"Referans SQL güvenli değil "
                f"(soru {item['id']}): {reason}"
            )

    return questions


def normalize_value(value):
    """Normalize numeric precision for result comparison."""
    if isinstance(value, float):
        return round(value, 2)
    return value


def normalize_rows(rows, ordered=False):
    """Compare row values, ignoring aliases and optional row order."""
    normalized = [
        [normalize_value(value) for value in row]
        for row in rows
    ]

    if ordered:
        return normalized

    return sorted(
        normalized,
        key=lambda row: json.dumps(
            row,
            ensure_ascii=False,
            default=str,
        ),
    )


def evaluate_sql(questions, answer_fn=None, oracle_fn=None):
    """Compare generated SQL results with reference SQL results."""
    if answer_fn is None:
        from db.sql_agent import answer_from_db

        answer_fn = answer_from_db

    if oracle_fn is None:
        oracle_fn = run_readonly_query

    details = []
    correct = 0

    for item in questions:
        question = item["question"]
        reference_sql = item["reference_sql"]

        expected = oracle_fn(reference_sql)

        try:
            actual = answer_fn(question)

            generated_sql = actual.get("sql", "")
            actual_rows = actual.get("rows", [])

            ordered = "ORDER BY" in reference_sql.upper()

            is_correct = (
                bool(generated_sql)
                and normalize_rows(
                    expected["rows"], ordered=ordered
                ) == normalize_rows(
                    actual_rows, ordered=ordered
                )
            )

            error = None if is_correct else actual.get("answer")

        except Exception as exc:
            generated_sql = ""
            actual_rows = []
            is_correct = False
            error = str(exc)

        if is_correct:
            correct += 1

        details.append({
            "id": item["id"],
            "question": question,
            "reference_sql": reference_sql,
            "generated_sql": generated_sql,
            "expected_rows": expected["rows"],
            "actual_rows": actual_rows,
            "correct": is_correct,
            "error": error,
        })

        status = "PASS" if is_correct else "FAIL"
        print(
            f"{status} | SQL #{item['id']}: {question}",
            flush=True,
        )

    total = len(questions)

    return {
        "correct": correct,
        "total": total,
        "accuracy": round(correct / total * 100, 2),
        "rate": round(correct / total, 4),
        "details": details,
    }


def run_all():
    """Run all three evaluations and persist the measured results."""
    # Validate annotations before any expensive LLM calls.
    retrieval_questions = load_retrieval_questions()

    from eval.recall_at_k import validate_labels

    validate_labels(retrieval_questions)

    if not config.DB_PATH.is_file():
        raise FileNotFoundError(
            "Company database bulunamadı. "
            "Önce python db/seed.py çalıştırın."
        )

    error = check_ollama()
    if error:
        raise RuntimeError(error)

    sql_questions = load_sql_questions()

    print("\n=== RECALL@3 ===", flush=True)
    recall_result = evaluate_recall(retrieval_questions)

    print(
        f"Recall@3: %{recall_result['accuracy']}",
        flush=True,
    )

    print("\n=== SQL ACCURACY ===", flush=True)
    sql_result = evaluate_sql(sql_questions)

    print(
        f"SQL Accuracy: %{sql_result['accuracy']}",
        flush=True,
    )

    print("\n=== ROUTER ACCURACY ===", flush=True)
    router_result = evaluate_router(
        load_router_questions()
    )

    print(
        f"Router Accuracy: %{router_result['accuracy']}",
        flush=True,
    )

    result = {
        "generated_at": datetime.now().astimezone().isoformat(
            timespec="seconds"
        ),
        "recall_at_3": recall_result,
        "sql_accuracy": sql_result,
        "router_accuracy": router_result,
    }

    RESULTS_PATH.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    print(f"\nSonuçlar kaydedildi: {RESULTS_PATH}")

    return result


def main():
    try:
        run_all()
    except (
        RuntimeError,
        ValueError,
        FileNotFoundError,
        OSError,
    ) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
