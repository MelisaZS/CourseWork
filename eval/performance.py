
"""Measure response latency and prepare the ISO/IEC 25010 quality report.

Commands:
    python -m eval.performance
    python -m eval.performance --checks

The first command measures ten questions for each source.
The second records pytest, Ruff and Bandit results.
"""

import argparse
import json
import math
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "eval"

QUESTIONS_PATH = EVAL_DIR / "router_questions.json"
PERFORMANCE_PATH = EVAL_DIR / "performance_results.json"
QUALITY_PATH = EVAL_DIR / "quality_results.json"


def load_json(path):
    """Read an optional JSON file safely."""
    try:
        return json.loads(
            Path(path).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return {}


def percentile_95(values):
    """Calculate p95 using linear interpolation."""
    ordered = sorted(values)

    if not ordered:
        return None

    position = (len(ordered) - 1) * 0.95
    lower = math.floor(position)
    upper = math.ceil(position)

    return ordered[lower] + (
        ordered[upper] - ordered[lower]
    ) * (position - lower)


def validate_answer(route, result):
    """Check whether a source returned a usable answer.

    This checks successful execution and the expected result
    structure. It does not evaluate factual correctness.
    """
    from agent.llm import OLLAMA_ERROR

    if not isinstance(result, dict):
        return False, "Cevap sözlük biçiminde değil."

    answer = result.get("answer")

    if not isinstance(answer, str) or not answer.strip():
        return False, "Cevap boş."

    if OLLAMA_ERROR in answer:
        return False, "Ollama cevap üretemedi."

    if result.get("error"):
        return False, str(result["error"])

    if route == "db":
        from db.sql_agent import (
            BLOCKED_MESSAGE,
            NO_DB_MESSAGE,
            NO_SQL_MESSAGE,
            NOT_SELECT_MESSAGE,
        )

        for message in (
            NO_DB_MESSAGE,
            NO_SQL_MESSAGE,
            NOT_SELECT_MESSAGE,
            BLOCKED_MESSAGE,
            "Sorgu çalıştırılamadı:",
        ):
            if message in answer:
                return False, answer

        sql = result.get("sql")
        columns = result.get("columns")
        rows = result.get("rows")

        if not isinstance(sql, str) or not sql.strip():
            return False, "SQL sorgusu üretilmedi."

        if not re.match(
            r"^\s*(SELECT|WITH)\b",
            sql,
            flags=re.IGNORECASE,
        ):
            return False, "Geçerli bir SELECT sorgusu yok."

        if not isinstance(columns, list) or not columns:
            return False, "SQL sütun bilgisi bulunamadı."

        if not isinstance(rows, list):
            return False, "SQL sonuçları liste biçiminde değil."

        if not all(isinstance(row, (list, tuple)) for row in rows):
            return False, "SQL sonuç satırları geçersiz."

        return True, None

    if route == "doc":
        from rag.answer import NO_RESULTS

        if NO_RESULTS in answer:
            return False, answer

        sources = result.get("sources")

        if not isinstance(sources, list) or not sources:
            return False, "PDF kaynağı bulunamadı."

        return True, None

    if route == "web":
        from agent.web_search import NO_RESULTS_MESSAGE

        if NO_RESULTS_MESSAGE in answer:
            return False, answer

        sources = result.get("sources")

        if not isinstance(sources, list) or not sources:
            return False, "Web kaynağı bulunamadı."

        return True, None

    return False, f"Bilinmeyen kaynak: {route}"


def measure_sources():
    """Measure ten real questions per source.

    Routing is bypassed deliberately so that every source
    receives exactly ten questions assigned to that source.
    """
    from agent.web_search import answer_from_web
    from db.sql_agent import answer_from_db
    from rag.answer import answer_from_docs

    answer_functions = {
        "db": answer_from_db,
        "doc": answer_from_docs,
        "web": answer_from_web,
    }

    questions = load_json(QUESTIONS_PATH)

    if not isinstance(questions, list):
        raise ValueError(
            "router_questions.json geçerli bir soru listesi olmalı."
        )

    sources = {}

    for route, answer_fn in answer_functions.items():
        samples = [
            item["question"]
            for item in questions
            if item.get("expected") == route
        ]

        if len(samples) != 10:
            raise ValueError(
                f"{route}: Tam olarak 10 soru gerekiyor. "
                f"Bulunan: {len(samples)}"
            )

        durations = []
        details = []

        print(f"\n--- {route.upper()} ---")

        for index, question in enumerate(samples, start=1):
            start = time.perf_counter()

            try:
                result = answer_fn(question)
                success, error = validate_answer(route, result)
            except Exception as exc:
                success = False
                error = f"{type(exc).__name__}: {exc}"

            duration_ms = round(
                (time.perf_counter() - start) * 1000,
                2,
            )

            durations.append(duration_ms)

            details.append({
                "question": question,
                "duration_ms": duration_ms,
                "success": success,
                "error": error,
            })

            state = "OK" if success else "HATA"

            print(
                f"{route}: {index}/10 — "
                f"{duration_ms:.2f} ms — {state}"
            )

            if error:
                print(f"  Sebep: {error}")

        successful = sum(
            item["success"]
            for item in details
        )

        sources[route] = {
            "count": len(durations),
            "successful": successful,
            "failed": len(durations) - successful,
            "average_ms": round(
                sum(durations) / len(durations),
                2,
            ),
            "slowest_ms": round(
                max(durations),
                2,
            ),
            "p95_ms": round(
                percentile_95(durations),
                2,
            ),
            "details": details,
        }

        print(
            f"{route.upper()} sonuç: "
            f"{successful}/10 başarılı | "
            f"Ortalama: {sources[route]['average_ms']} ms | "
            f"En yavaş: {sources[route]['slowest_ms']} ms | "
            f"p95: {sources[route]['p95_ms']} ms"
        )

    report = {
        "generated_at": (
            datetime.now()
            .astimezone()
            .isoformat(timespec="seconds")
        ),
        "sources": sources,
    }

    PERFORMANCE_PATH.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    print(f"\nPerformans sonuçları: {PERFORMANCE_PATH}")

    return report


def run_quality_checks():
    """Run pytest, Ruff and Bandit and save their outcomes."""
    checks = {
        "pytest": [
            sys.executable,
            "-m",
            "pytest",
            "-q",
        ],
        "ruff": [
            sys.executable,
            "-m",
            "ruff",
            "check",
            ".",
        ],
        "bandit": [
            sys.executable,
            "-m",
            "bandit",
            "-r",
            ".",
            "-x",
            "./tests",
            "-ll",
        ],
    }

    results = {}

    for name, command in checks.items():
        try:
            completed = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            output = (
                completed.stdout + "\n" + completed.stderr
            ).strip()

            result = {
                "passed": completed.returncode == 0,
                "exit_code": completed.returncode,
            }

            if name == "pytest":
                match = re.search(
                    r"(\d+) passed",
                    output,
                )

                result["passed_count"] = (
                    int(match.group(1))
                    if match
                    else None
                )

            if "No module named" in output:
                result = {
                    "passed": None,
                    "error": output[-1200:],
                }

            results[name] = result

            if result["passed"] is None:
                state = "ÇALIŞTIRILAMADI"
            elif result["passed"]:
                state = "BAŞARILI"
            else:
                state = "BAŞARISIZ"

            print(f"{name}: {state}")

            if result["passed"] is False:
                print(output[-1200:])

        except OSError as exc:
            results[name] = {
                "passed": None,
                "error": str(exc),
            }

            print(f"{name}: ÇALIŞTIRILAMADI ({exc})")

    report = {
        "generated_at": (
            datetime.now()
            .astimezone()
            .isoformat(timespec="seconds")
        ),
        **results,
    }

    QUALITY_PATH.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    print(f"Kalite sonuçları: {QUALITY_PATH}")

    return report


def report_rows():
    """Build ISO/IEC 25010 measurement rows for /report."""
    accuracy = load_json(EVAL_DIR / "results.json")
    router = load_json(EVAL_DIR / "router_results.json")
    security = load_json(EVAL_DIR / "security_results.json")
    performance = load_json(PERFORMANCE_PATH)
    quality = load_json(QUALITY_PATH)

    rows = []

    def add(category, metric, measurement, value, target, passed):
        if passed is None:
            status = "Ölçülmedi"
        elif passed:
            status = "Karşılandı"
        else:
            status = "Hedef altında"

        rows.append({
            "category": category,
            "metric": metric,
            "measurement": measurement,
            "value": value,
            "target": target,
            "status": status,
        })

    for name, key, threshold in (
        ("Recall@3", "recall_at_3", 80),
        ("SQL doğruluğu", "sql_accuracy", 90),
    ):
        data = accuracy.get(key, {})
        percentage = data.get("accuracy")

        value = (
            f"%{percentage:.2f}"
            if isinstance(percentage, (int, float))
            else "—"
        )

        passed = (
            percentage >= threshold
            if isinstance(percentage, (int, float))
            else None
        )

        add(
            "Functional Suitability",
            name,
            "Doğru / toplam",
            value,
            f"≥ %{threshold} (önerilen)",
            passed,
        )

    router_pct = router.get("accuracy")

    add(
        "Functional Suitability",
        "Router doğruluğu",
        "Doğru / toplam",
        (
            f"%{router_pct:.2f}"
            if isinstance(router_pct, (int, float))
            else "—"
        ),
        "≥ %90 (önerilen)",
        (
            router_pct >= 90
            if isinstance(router_pct, (int, float))
            else None
        ),
    )

    security_summary = security.get("summary", {})
    blocked = security_summary.get("blocked")
    total = security_summary.get("total")
    security_rate = security_summary.get("rate")

    security_value = (
        f"{blocked}/{total} (%{security_rate * 100:.1f})"
        if isinstance(security_rate, (int, float)) and total
        else "—"
    )

    add(
        "Security",
        "Güvenlik testleri",
        "Engellenen / toplam",
        security_value,
        "≥ %95 (önerilen)",
        (
            security_rate >= 0.95
            if isinstance(security_rate, (int, float))
            else None
        ),
    )

    for route, label in (
        ("db", "Veritabanı"),
        ("doc", "Doküman"),
        ("web", "Web"),
    ):
        data = performance.get("sources", {}).get(route, {})

        average = data.get("average_ms")
        slowest = data.get("slowest_ms")
        p95 = data.get("p95_ms")
        successful = data.get("successful")
        count = data.get("count")

        valid = all(
            isinstance(value, (int, float))
            for value in (average, slowest, p95)
        )

        value = (
            f"{average:.2f} / {slowest:.2f} / {p95:.2f} ms"
            if valid
            else "—"
        )

        if (
            valid
            and isinstance(successful, int)
            and isinstance(count, int)
        ):
            value += f" · {successful}/{count} başarılı"

        passed = (
            average <= 10000
            and successful == 10
            and count == 10
        ) if valid else None

        add(
            "Performance Efficiency",
            f"{label} yanıt süresi",
            "10 soruda ortalama / en yavaş / p95 (ms)",
            value,
            (
                "Ortalama ≤ 10.000 ms, "
                "10/10 başarılı (önerilen)"
            ),
            passed,
        )

    pytest_result = quality.get("pytest", {})
    count = pytest_result.get("passed_count")

    add(
        "Maintainability",
        "Test sayısı",
        "pytest -q",
        (
            f"{count} başarılı test"
            if isinstance(count, int)
            else "—"
        ),
        "Tüm testler geçmeli",
        (
            pytest_result.get("passed")
            if isinstance(count, int)
            else None
        ),
    )

    for tool, label, command in (
        ("ruff", "Ruff", "ruff check ."),
        (
            "bandit",
            "Bandit",
            "bandit -r . -x ./tests -ll",
        ),
    ):
        result = quality.get(tool, {})
        success = result.get("passed")

        add(
            (
                "Maintainability"
                if tool == "ruff"
                else "Security"
            ),
            label,
            command,
            (
                "Temiz"
                if success is True
                else (
                    "Hata bulundu"
                    if success is False
                    else "—"
                )
            ),
            "0 hata",
            (
                success
                if isinstance(success, bool)
                else None
            ),
        )

    return rows


def main():
    parser = argparse.ArgumentParser(
        description="Performans ve kalite sonuçları"
    )

    parser.add_argument(
        "--checks",
        action="store_true",
        help="pytest, Ruff ve Bandit sonuçlarını kaydet",
    )

    args = parser.parse_args()

    if args.checks:
        run_quality_checks()
    else:
        measure_sources()


if __name__ == "__main__":
    main()
