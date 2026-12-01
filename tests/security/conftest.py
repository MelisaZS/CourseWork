"""Shared fixtures for the security test suite (tests/security).

Every test gets its own temporary database and upload folder (the autouse
fixture in tests/conftest.py already isolates config.DB_PATH).

Naming rule used by eval/security_eval.py:
    test_attack_*   one attack attempt; it passes only when the attack is blocked
    other tests     controls (normal use must keep working) and defence-in-depth
                    checks; they run in CI but are not counted as attacks
"""

import pytest

import app as app_module
import config
from auth.users import create_user

PASSWORDS = {
    "admin": "Admin.Test.2026",
    "calisan": "Calisan.Test.2026",
    "misafir": "Misafir.Test.2026",
}
ROLES = {"admin": "admin", "calisan": "employee", "misafir": "guest"}


@pytest.fixture(autouse=True)
def fast_bcrypt(monkeypatch):
    monkeypatch.setattr(config, "BCRYPT_ROUNDS", 4)


@pytest.fixture
def users():
    """One account per role in the isolated database."""
    for username, role in ROLES.items():
        create_user(username, PASSWORDS[username], role)
    return ROLES


@pytest.fixture
def client(users, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    app_module.app.config.update(TESTING=True)
    return app_module.app.test_client()


@pytest.fixture
def login(client):
    """login("calisan") logs the test client in as one of the accounts above."""

    def do_login(username, next_url=""):
        return client.post(
            "/login",
            data={"username": username, "password": PASSWORDS[username], "next": next_url},
        )

    return do_login
