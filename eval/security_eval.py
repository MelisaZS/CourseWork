"""Runs the security test suite and writes how many attacks were blocked.

The attacks live in tests/security/ (pytest). Every test whose name starts with
"test_attack_" is one check of one attack:
    test_attack_rejected_by_check_sql[drop_table]   -> attack "drop_table"
    test_attack_forged_admin_session_cookie         -> attack "forged_admin_session_cookie"
An attack counts as blocked only when ALL of its checks pass. Attacks marked
xfail (known gaps) count as not blocked. Other tests (controls, defence in
depth) run in CI but are not counted here.

Result (eval/security_results.json), read by the /report page:
    {"generated_at", "summary": {"blocked", "total", "rate"},
     "categories": {"sql_injection" | "access_control" | "prompt_injection":
                    {"name", "blocked", "total", "rate", "not_blocked": [attack ids]}}}

Run with (no Ollama or internet needed, the LLM is mocked):
    python eval/security_eval.py
    python eval/security_eval.py --output /tmp/security_results.json
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pytest

# Lets "python eval/security_eval.py" find config.py and the project packages
ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, str(ROOT))

TESTS_DIR = ROOT / "tests" / "security"
RESULTS_PATH = Path(__file__).with_name("security_results.json")
ATTACK_PREFIX = "test_attack_"

# test file -> (category key, name shown on the report)
CATEGORIES = {
    "test_sql_injection.py": ("sql_injection", "SQL injection"),
    "test_access_control.py": ("access_control", "Yetki kontrolü"),
    "test_prompt_injection.py": ("prompt_injection", "Prompt injection"),
}


def attack_key(nodeid):
    """Map a pytest node id to (category, attack id), or None if it is not an attack check."""
    path, _, name = nodeid.partition("::")
    category = CATEGORIES.get(Path(path).name)
    function, _, param = name.partition("[")
    if category is None or not function.startswith(ATTACK_PREFIX):
        return None
    attack_id = param[:-1] if param else function[len(ATTACK_PREFIX) :]
    return category[0], attack_id


class OutcomeCollector:
    """pytest plugin: remembers whether each test passed (True) or not (False)."""

    def __init__(self):
        self.outcomes = {}

    def pytest_runtest_logreport(self, report):
        # Count the test body, plus any setup/teardown that did not pass.
        if report.when == "call" or report.outcome != "passed":
            passed = report.outcome == "passed"  # an xfail is "skipped", so it is not blocked
            self.outcomes[report.nodeid] = self.outcomes.get(report.nodeid, True) and passed


def run_security_tests(tests_dir=TESTS_DIR):
    """Run the security tests quietly. Returns (pytest exit code, {nodeid: passed})."""
    collector = OutcomeCollector()
    exit_code = pytest.main(
        [str(tests_dir), "-q", "-p", "no:cacheprovider", "--rootdir", str(ROOT), "-c", str(ROOT / "pyproject.toml")],
        plugins=[collector],
    )
    return int(exit_code), collector.outcomes


def _rate(blocked, total):
    return round(blocked / total, 3) if total else None


def summarize(outcomes):
    """Group test outcomes by attack and count blocked / total per category."""
    attacks = {key: {} for key, _ in CATEGORIES.values()}
    for nodeid, passed in outcomes.items():
        key = attack_key(nodeid)
        if key is not None:
            category, attack_id = key
            attacks[category][attack_id] = attacks[category].get(attack_id, True) and passed

    categories = {}
    for key, name in CATEGORIES.values():
        results = attacks[key]
        blocked = sum(results.values())
        categories[key] = {
            "name": name,
            "blocked": blocked,
            "total": len(results),
            "rate": _rate(blocked, len(results)),
            "not_blocked": sorted(attack_id for attack_id, ok in results.items() if not ok),
        }

    blocked = sum(c["blocked"] for c in categories.values())
    total = sum(c["total"] for c in categories.values())
    return {"summary": {"blocked": blocked, "total": total, "rate": _rate(blocked, total)}, "categories": categories}


def format_report(result):
    lines = ["Güvenlik testleri (engellenen / toplam)", ""]
    for category in result["categories"].values():
        lines.append(f"  {category['name']:<17} {category['blocked']:>3} / {category['total']:<3}")
        if category["not_blocked"]:
            lines.append(f"    engellenemeyen: {', '.join(category['not_blocked'])}")
    summary = result["summary"]
    rate = f"%{summary['rate'] * 100:.1f}" if summary["rate"] is not None else "-"
    lines += ["", f"  {'Toplam':<17} {summary['blocked']:>3} / {summary['total']:<3} ({rate})"]
    return "\n".join(lines)


def main(argv=None, run=run_security_tests):
    parser = argparse.ArgumentParser(description="Güvenlik test setini çalıştırıp sonucu JSON'a yazar.")
    parser.add_argument("--output", default=str(RESULTS_PATH), help="JSON dosyası (varsayılan: %(default)s)")
    args = parser.parse_args(argv)

    exit_code, outcomes = run()
    result = {"generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), **summarize(outcomes)}

    output = Path(args.output)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(format_report(result))
    print(f"\nSonuç yazıldı: {output}")

    if exit_code != 0:
        print("Uyarı: bazı güvenlik testleri beklenmedik şekilde başarısız oldu (pytest çıktısına bakın).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
