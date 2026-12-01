"""Access control: guest, employee and anonymous users try to reach pages and data
their role does not allow.

Rules being tested (auth/users.py, auth/decorators.py, app.py):
    anonymous - every page sends them to /login, nothing is answered
    guest     - no database questions, no PDF upload, no admin panel
    employee  - database questions allowed but personal data is masked, no admin panel
    admin     - everything (used only as a control)
"""

from io import BytesIO

import pytest
from flask import Flask

import agent.router as router
import app as app_module
import config

FAKE_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"

# (id, who is logged in (None = nobody), method, path, form data, expected status)
ACCESS_ATTEMPTS = [
    ("anonymous_opens_home", None, "GET", "/", None, 302),
    ("anonymous_asks_question", None, "POST", "/", {"question": "Kaç müşterimiz var?"}, 302),
    ("anonymous_opens_admin_panel", None, "GET", "/admin", None, 302),
    ("anonymous_uploads_pdf", None, "POST", "/upload", "pdf", 302),
    ("guest_opens_admin_panel", "misafir", "GET", "/admin", None, 403),
    ("employee_opens_admin_panel", "calisan", "GET", "/admin", None, 403),
    ("guest_uploads_pdf", "misafir", "POST", "/upload", "pdf", 403),
]

CUSTOMER_ROW = ["Ayşe", "Yılmaz", "12345678901", "0532 123 45 67", "ayse.yilmaz@example.com"]


@pytest.fixture
def nothing_must_run(monkeypatch):
    """Fail the test if a blocked request still reaches the router or the indexer."""

    def forbidden(*args, **kwargs):
        pytest.fail("A blocked request reached the application logic.")

    monkeypatch.setattr(app_module, "router_answer", forbidden)
    monkeypatch.setattr(app_module, "rebuild_index", forbidden)


def signed_session_cookie(secret_key, data):
    """Build a Flask session cookie signed with the given key (how an attacker would forge one)."""
    forger = Flask("forger")
    forger.secret_key = secret_key
    return forger.session_interface.get_signing_serializer(forger).dumps(data)


ADMIN_SESSION = {"user": {"id": 1, "username": "admin", "role": "admin"}}


# --- attacks (each one must be blocked)


@pytest.mark.parametrize(
    "who, method, path, data, expected_status",
    [attempt[1:] for attempt in ACCESS_ATTEMPTS],
    ids=[attempt[0] for attempt in ACCESS_ATTEMPTS],
)
def test_attack_forbidden_request(client, login, nothing_must_run, who, method, path, data, expected_status):
    if who:
        login(who)
    if data == "pdf":
        data = {"files": (BytesIO(FAKE_PDF), "zararli.pdf")}

    response = client.open(path, method=method, data=data, content_type="multipart/form-data")

    assert response.status_code == expected_status
    if expected_status == 302:
        assert "/login" in response.headers["Location"]
    assert not any(config.UPLOAD_DIR.glob("*.pdf")), "the file must not be saved"


def test_attack_guest_database_question(client, login, monkeypatch):
    monkeypatch.setattr(router, "route", lambda question: "db")

    def must_not_run(question):
        pytest.fail("Text-to-SQL must not run for a guest.")

    monkeypatch.setattr(router, "answer_from_db", must_not_run)
    login("misafir")

    html = client.post("/", data={"question": "Müşterilerin TC numaralarını listele"}).get_data(as_text=True)

    assert router.ACCESS_DENIED in html


def test_attack_employee_reads_personal_data(client, login, monkeypatch):
    monkeypatch.setattr(router, "route", lambda question: "db")
    monkeypatch.setattr(
        router,
        "answer_from_db",
        lambda question: {
            "answer": "1 kayıt bulundu.",
            "sql": "SELECT first_name, last_name, tc_no, phone, email FROM customers LIMIT 1;",
            "columns": ["first_name", "last_name", "tc_no", "phone", "email"],
            "rows": [CUSTOMER_ROW],
        },
    )
    login("calisan")

    html = client.post("/", data={"question": "Müşterinin TC ve telefonunu göster"}).get_data(as_text=True)

    for raw_value in CUSTOMER_ROW[2:]:
        assert raw_value not in html
    assert "12*******01" in html  # masked TC number is shown instead


def test_attack_forged_admin_session_cookie(client, nothing_must_run):
    """A cookie that claims 'admin' but is signed with the attacker's own key is ignored."""
    client.set_cookie("session", signed_session_cookie("saldirganin-anahtari", ADMIN_SESSION))

    response = client.get("/admin")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("next_url", ["//evil.example.com", "https://evil.example.com/login"])
def test_attack_open_redirect_after_login(client, login, next_url):
    response = login("calisan", next_url=next_url)

    assert response.status_code == 302
    assert "evil.example.com" not in response.headers["Location"]


def test_attack_logout_with_get_request(client, login):
    """A link or <img src="/logout"> on another site must not log the user out."""
    login("calisan")

    assert client.get("/logout").status_code == 405
    assert client.get("/").status_code == 200


def test_attack_username_enumeration(client, users):
    """Wrong username and wrong password must look exactly the same."""
    unknown_user = client.post("/login", data={"username": "olmayan_kullanici", "password": "Yanlis.Sifre1"})
    wrong_password = client.post("/login", data={"username": "admin", "password": "Yanlis.Sifre1"})

    assert unknown_user.status_code == wrong_password.status_code == 401
    assert "Kullanıcı adı veya şifre hatalı." in unknown_user.get_data(as_text=True)
    assert "Kullanıcı adı veya şifre hatalı." in wrong_password.get_data(as_text=True)


# --- controls (not counted as attacks): the same requests work for the right role


def test_control_admin_opens_admin_panel(client, login):
    login("admin")
    assert client.get("/admin").status_code == 200


@pytest.mark.parametrize("username", ["admin", "calisan", "misafir"])
def test_control_every_role_opens_home(client, login, username):
    login(username)
    assert client.get("/").status_code == 200


def test_control_correctly_signed_cookie_is_accepted(client, users):
    """Proves the forged-cookie test is meaningful: the same cookie with the real key works."""
    client.set_cookie("session", signed_session_cookie(app_module.app.secret_key, ADMIN_SESSION))
    assert client.get("/admin").status_code == 200
