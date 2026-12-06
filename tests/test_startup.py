"""Tests for startup.py (first-start setup used by Docker) and the Docker files.

Ollama, the embedding model and the internet are never used: they are replaced with fakes.
"""

import json
import os
import subprocess
import sys

import pytest
import requests

import config
import startup

ROOT = config.BASE_DIR


class FakeResponse:
    def __init__(self, data=None, lines=()):
        self.data = data or {}
        self.lines = [json.dumps(line).encode() for line in lines]

    def raise_for_status(self):
        pass

    def json(self):
        return self.data

    def iter_lines(self):
        return iter(self.lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def tags(*names):
    return FakeResponse({"models": [{"name": name} for name in names]})


@pytest.fixture(autouse=True)
def quiet_and_isolated(tmp_path, monkeypatch):
    """Index lives in a temp folder; the database is already isolated by conftest.py."""
    monkeypatch.setattr(config, "INDEX_PATH", tmp_path / "index.json")
    monkeypatch.setattr(config, "BCRYPT_ROUNDS", 4)
    monkeypatch.setattr(config, "OLLAMA_URL", "http://ollama:11434")
    monkeypatch.delenv("CREATE_DEMO_USERS", raising=False)


# --- config: values from the environment -------------------------------------


def run_config(env_overrides):
    env = {k: v for k, v in os.environ.items() if k not in ("OLLAMA_URL", "OLLAMA_MODEL", "FLASK_HOST", "FLASK_PORT")}
    env.update(env_overrides)
    code = "import config; print(config.OLLAMA_URL, config.OLLAMA_MODEL, config.FLASK_HOST, config.FLASK_PORT)"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return result.stdout.split()


def test_config_defaults_are_unchanged_without_environment():
    assert run_config({}) == ["http://localhost:11434", "llama3.2", "127.0.0.1", "5000"]


def test_config_reads_docker_settings_from_environment():
    values = run_config({"OLLAMA_URL": "http://ollama:11434", "OLLAMA_MODEL": "llama3.2:1b",
                         "FLASK_HOST": "0.0.0.0", "FLASK_PORT": "8000"})
    assert values == ["http://ollama:11434", "llama3.2:1b", "0.0.0.0", "8000"]


# --- waiting for Ollama and downloading the model -----------------------------


def test_wait_for_ollama_retries_until_it_answers(monkeypatch):
    calls = []

    def flaky_get(url, timeout):
        calls.append(url)
        if len(calls) < 3:
            raise requests.ConnectionError("not up yet")
        return tags()

    monkeypatch.setattr(startup.requests, "get", flaky_get)
    assert startup.wait_for_ollama(sleep=lambda s: None) is True
    assert calls == ["http://ollama:11434/api/tags"] * 3


def test_wait_for_ollama_gives_up_after_timeout(monkeypatch):
    def offline(*args, **kwargs):
        raise requests.ConnectionError("offline")

    clock = iter(range(0, 1000, 10))  # every check moves the fake clock 10 s forward
    monkeypatch.setattr(startup.requests, "get", offline)
    assert startup.wait_for_ollama(timeout=30, sleep=lambda s: None, clock=lambda: next(clock)) is False


def test_has_model_matches_tags():
    assert startup.has_model(["llama3.2:latest"], "llama3.2")
    assert startup.has_model(["llama3.2:1b"], "llama3.2:1b")
    assert not startup.has_model(["llama3.2:latest"], "llama3.2:1b")
    assert not startup.has_model(["mistral:latest"], "llama3.2")


def test_ensure_model_does_not_download_an_installed_model(monkeypatch):
    monkeypatch.setattr(startup.requests, "get", lambda *a, **k: tags("llama3.2:latest"))

    def no_pull(*args, **kwargs):
        raise AssertionError("must not download an installed model")

    monkeypatch.setattr(startup.requests, "post", no_pull)
    assert startup.ensure_model("llama3.2") is True


def test_ensure_model_downloads_a_missing_model(monkeypatch, capsys):
    sent = {}

    def fake_pull(url, json, stream, timeout):
        sent.update(url=url, body=json)
        return FakeResponse(lines=[
            {"status": "pulling manifest"},
            {"status": "downloading", "total": 100, "completed": 50},
            {"status": "downloading", "total": 100, "completed": 100},
            {"status": "success"},
        ])

    monkeypatch.setattr(startup.requests, "get", lambda *a, **k: tags())
    monkeypatch.setattr(startup.requests, "post", fake_pull)

    assert startup.ensure_model("llama3.2") is True
    assert sent == {"url": "http://ollama:11434/api/pull", "body": {"model": "llama3.2", "stream": True}}
    assert "%100" in capsys.readouterr().out


def test_ensure_model_reports_a_failed_download(monkeypatch):
    monkeypatch.setattr(startup.requests, "get", lambda *a, **k: tags())
    failed = FakeResponse(lines=[{"error": "pull model manifest: file does not exist"}])
    monkeypatch.setattr(startup.requests, "post", lambda *a, **k: failed)
    assert startup.ensure_model("llama3.2") is False


def test_ensure_model_does_not_crash_when_ollama_breaks(monkeypatch):
    def broken(*args, **kwargs):
        raise requests.ConnectionError("connection reset")

    monkeypatch.setattr(startup.requests, "get", broken)
    assert startup.ensure_model("llama3.2") is False


# --- index, database, demo users ----------------------------------------------


def test_index_is_built_only_when_missing():
    builds = []

    def fake_rebuild():
        builds.append(1)
        config.INDEX_PATH.write_text("{}", encoding="utf-8")
        return {"chunks": [{"text": "a"}, {"text": "b"}]}

    assert startup.ensure_index(rebuild=fake_rebuild) is True
    assert startup.ensure_index(rebuild=fake_rebuild) is False
    assert len(builds) == 1


def test_database_is_seeded_only_when_missing():
    from db.database import run_query

    assert startup.ensure_database() is True
    assert run_query("SELECT COUNT(*) FROM customers")["rows"][0][0] == 200
    assert startup.ensure_database() is False  # second start: already there


def test_demo_users_are_created_once():
    from auth.users import list_users

    startup.ensure_database()
    assert startup.ensure_demo_users() == ["admin", "calisan", "misafir"]
    assert startup.ensure_demo_users() == []  # users exist now
    assert {u["role"] for u in list_users()} == {"admin", "employee", "guest"}


def test_demo_users_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("CREATE_DEMO_USERS", "0")
    assert startup.ensure_demo_users() == []


def test_main_prepares_everything_then_starts_app_py(monkeypatch):
    steps = []
    monkeypatch.setattr(startup, "wait_for_ollama", lambda: steps.append("wait") or True)
    monkeypatch.setattr(startup, "ensure_model", lambda: steps.append("model"))
    monkeypatch.setattr(startup, "ensure_index", lambda: steps.append("index"))
    monkeypatch.setattr(startup, "ensure_database", lambda: steps.append("database"))
    monkeypatch.setattr(startup, "ensure_demo_users", lambda: steps.append("users"))
    monkeypatch.setattr(startup.os, "execv", lambda path, args: steps.append(("run", args[1])))

    startup.main()

    assert steps == ["wait", "model", "index", "database", "users", ("run", str(ROOT / "app.py"))]


def test_main_still_starts_the_app_without_ollama(monkeypatch):
    steps = []
    monkeypatch.setattr(startup, "wait_for_ollama", lambda: False)
    monkeypatch.setattr(startup, "ensure_model", lambda: steps.append("model"))
    for name in ("ensure_index", "ensure_database", "ensure_demo_users"):
        monkeypatch.setattr(startup, name, lambda: None)
    monkeypatch.setattr(startup.os, "execv", lambda path, args: steps.append("run"))

    startup.main()
    assert steps == ["run"]  # no model download, but the app opens


# --- Docker files --------------------------------------------------------------


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_dockerfile_installs_requirements_and_starts_through_startup():
    dockerfile = read("Dockerfile")
    assert dockerfile.startswith("#") and "FROM python:3.12-slim" in dockerfile
    assert "pip install -r requirements.txt" in dockerfile
    assert "download.pytorch.org/whl/cpu" in dockerfile  # no CUDA libraries in the image
    assert 'CMD ["python", "startup.py"]' in dockerfile


def test_compose_has_app_and_ollama_connected_by_service_name():
    compose = read("docker-compose.yml")
    assert "\n  ollama:\n" in compose and "\n  app:\n" in compose
    assert "OLLAMA_URL: ${OLLAMA_URL:-http://ollama:11434}" in compose
    assert "./data:/app/data" in compose and "./uploads:/app/uploads" in compose
    assert "condition: service_healthy" in compose


def test_dockerignore_keeps_secrets_and_local_data_out_of_the_image():
    ignored = read(".dockerignore").split()
    for entry in (".env", ".git", "data/*.db", "data/index.json", "uploads"):
        assert entry in ignored


# --- settings from .env, encryption warning, published port -------------------


def test_config_reads_secret_key_from_a_local_env_file(tmp_path):
    (tmp_path / "config.py").write_text(read("config.py"), encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET_KEY=from-env-file\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "SECRET_KEY"}
    command = [sys.executable, "-c", "import config; print(config.SECRET_KEY)"]

    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "from-env-file"

    # A value already in the environment (Docker, CI) wins over the file
    env["SECRET_KEY"] = "from-environment"
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "from-environment"


def test_startup_warns_when_personal_fields_will_not_be_encrypted(monkeypatch, capsys):
    monkeypatch.delenv("FERNET_KEY", raising=False)
    assert startup.warn_if_not_encrypting() is True
    assert "ŞİFRELENMEDEN" in capsys.readouterr().out

    monkeypatch.setenv("FERNET_KEY", "any-key")
    assert startup.warn_if_not_encrypting() is False
    assert capsys.readouterr().out == ""


def test_compose_publishes_the_app_on_this_computer_only():
    compose = read("docker-compose.yml")
    assert '- "127.0.0.1:5000:5000"' in compose
    assert '- "5000:5000"' not in compose
