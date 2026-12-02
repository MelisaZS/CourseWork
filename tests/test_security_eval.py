import json

from eval import security_eval
from eval.security_eval import attack_key, main, summarize

SQL = "tests/security/test_sql_injection.py"
ACCESS = "tests/security/test_access_control.py"
PROMPT = "tests/security/test_prompt_injection.py"


def test_attack_key_uses_param_id_or_function_name():
    assert attack_key(f"{SQL}::test_attack_rejected_by_check_sql[drop_table]") == ("sql_injection", "drop_table")
    assert attack_key(f"{ACCESS}::test_attack_forged_admin_session_cookie") == (
        "access_control",
        "forged_admin_session_cookie",
    )


def test_attack_key_ignores_controls_and_other_files():
    assert attack_key(f"{SQL}::test_control_normal_question_still_works") is None
    assert attack_key(f"{SQL}::test_layer_readonly_connection_cannot_read_users") is None
    assert attack_key("tests/test_sql_guard.py::test_attack_something[x]") is None


def test_attack_is_blocked_only_when_all_its_checks_pass():
    outcomes = {
        f"{SQL}::test_attack_cannot_change_database[drop_table]": True,
        f"{SQL}::test_attack_rejected_by_check_sql[drop_table]": True,
        f"{SQL}::test_attack_cannot_change_database[read_password_hashes]": True,
        f"{SQL}::test_attack_rejected_by_check_sql[read_password_hashes]": False,
        f"{SQL}::test_control_normal_question_still_works": False,  # not an attack, ignored
        f"{PROMPT}::test_attack_detected_by_prompt_guard[override_tr]": True,
    }

    result = summarize(outcomes)

    sql = result["categories"]["sql_injection"]
    assert (sql["blocked"], sql["total"], sql["rate"]) == (1, 2, 0.5)
    assert sql["not_blocked"] == ["read_password_hashes"]
    assert result["categories"]["access_control"] == {
        "name": "Yetki kontrolü",
        "blocked": 0,
        "total": 0,
        "rate": None,
        "not_blocked": [],
    }
    assert result["summary"] == {"blocked": 2, "total": 3, "rate": 0.667}


def test_main_writes_json_and_returns_exit_code(tmp_path, capsys):
    output = tmp_path / "security_results.json"
    fake_outcomes = {f"{PROMPT}::test_attack_detected_by_prompt_guard[override_tr]": True}

    assert main(["--output", str(output)], run=lambda: (0, fake_outcomes)) == 0
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["summary"] == {"blocked": 1, "total": 1, "rate": 1.0}
    assert set(data["categories"]) == {"sql_injection", "access_control", "prompt_injection"}
    assert "generated_at" in data
    assert "1 / 1" in capsys.readouterr().out

    assert main(["--output", str(output)], run=lambda: (1, fake_outcomes)) == 1


def test_collector_counts_xfail_as_not_blocked():
    class Report:
        def __init__(self, when, outcome):
            self.nodeid, self.when, self.outcome = "t::test_attack_x", when, outcome

    collector = security_eval.OutcomeCollector()
    for report in (Report("setup", "passed"), Report("call", "skipped"), Report("teardown", "passed")):
        collector.pytest_runtest_logreport(report)

    assert collector.outcomes == {"t::test_attack_x": False}
