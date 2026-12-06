"""Flask application tests."""

from io import BytesIO

import pytest

import app as app_module
import config


@pytest.fixture
def client():
    app_module.app.config.update(TESTING=True)
    test_client = app_module.app.test_client()
    # Pages need a login since Week 3; these tests run as an admin user.
    with test_client.session_transaction() as session:
        session["user"] = {"id": 1, "username": "admin", "role": "admin"}
    return test_client


def test_home_page(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "PDF AI Search" in response.get_data(as_text=True)


def test_empty_question(client, monkeypatch):
    def unexpected_answer(question, **kwargs):
        pytest.fail("Boş soruda router çağrılmamalı")

    monkeypatch.setattr(
        app_module,
        "router_answer",
        unexpected_answer,
    )

    response = client.post("/", data={"question": "  "})

    assert response.status_code == 200
    assert "Lütfen bir soru girin." in response.get_data(as_text=True)


def test_answer_and_sources(client, monkeypatch):
    def fake_answer(question, **kwargs):
        assert question == "Büyük dil modeli nedir?"

        return {
            "route": "doc",
            "answer": "LLM, büyük dil modeli anlamına gelir.",
            "sources": [{"source": "example.pdf", "page": 7}],
            "matches": [
                {
                    "source": "example.pdf",
                    "page": 7,
                    "text": "PDF'ten alınan örnek metin.",
                    "score": 0.95,
                }
            ],
        }

    monkeypatch.setattr(app_module, "router_answer", fake_answer)

    response = client.post(
        "/",
        data={"question": "Büyük dil modeli nedir?"},
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "LLM, büyük dil modeli anlamına gelir." in html
    assert "example.pdf – sayfa 7" in html
    assert "Skor 0.950" in html
    assert "PDF&#39;ten alınan örnek metin." in html


def test_database_answer(client, monkeypatch):
    def fake_answer(question, **kwargs):
        return {
            "route": "db",
            "answer": "Sonuç: 200",
            "sql": "SELECT COUNT(*) FROM customers;",
            "columns": ["count"],
            "rows": [[200]],
            "sources": [],
        }

    monkeypatch.setattr(app_module, "router_answer", fake_answer)

    response = client.post(
        "/",
        data={"question": "Kaç müşterimiz var?"},
    )

    assert response.status_code == 200
    assert "Sonuç: 200" in response.get_data(as_text=True)


def test_web_answer(client, monkeypatch):
    def fake_answer(question, **kwargs):
        return {
            "route": "web",
            "answer": "Güncel arama bilgisi.",
            "sources": ["https://example.com"],
        }

    monkeypatch.setattr(app_module, "router_answer", fake_answer)

    response = client.post(
        "/",
        data={"question": "Bugün dolar kaç TL?"},
    )

    assert response.status_code == 200
    assert "Güncel arama bilgisi." in response.get_data(as_text=True)


def test_reject_non_pdf(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path)
    response = client.post(
        "/upload",
        data={"files": (BytesIO(b"not a pdf"), "image.png")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []


def test_multiple_pdf_upload(client, monkeypatch, tmp_path, pdf_bytes):
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path)
    calls = []

    def fake_rebuild_index():
        calls.append("rebuild")

    monkeypatch.setattr(
        app_module,
        "rebuild_index",
        fake_rebuild_index,
    )
    monkeypatch.setattr(app_module, "summarize_pdf", lambda path: "Örnek özet.")
    response = client.post(
        "/upload",
        data={
            "files": [
                (BytesIO(pdf_bytes), "first.pdf"),
                (BytesIO(pdf_bytes), "second.pdf"),
            ]
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert (tmp_path / "first.pdf").exists()
    assert (tmp_path / "second.pdf").exists()
    assert calls == ["rebuild"]
    assert "2 PDF" in response.get_data(as_text=True)


def test_web_answer_shows_source_link(client, monkeypatch):
    def fake_answer(question, **kwargs):
        return {
            "route": "web",
            "answer": "Güncel bilgi.",
            "sources": ["https://example.com/a"],
        }

    monkeypatch.setattr(app_module, "router_answer", fake_answer)

    response = client.post("/", data={"question": "Güncel bilgi nedir?"})
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Kaynak: Web" in html
    assert 'href="https://example.com/a" target="_blank" rel="noopener"' in html


def test_database_answer_hides_empty_search_results(client, monkeypatch):
    def fake_answer(question, **kwargs):
        return {
            "route": "db",
            "answer": "Toplam 200 müşteri bulunmaktadır.",
            "sql": "SELECT COUNT(*) FROM customers;",
            "columns": ["count"],
            "rows": [[200]],
            "sources": [],
        }

    monkeypatch.setattr(app_module, "router_answer", fake_answer)

    response = client.post(
        "/",
        data={"question": "Toplam kaç müşterimiz var?"},
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Kaynak: Veritabanı" in html
    assert "SELECT COUNT(*) FROM customers;" in html
    assert "SEARCH RESULTS" not in html


# --- upload: unreadable files and size limit

def _upload(client, files):
    return client.post(
        "/upload",
        data={"files": [(BytesIO(content), name) for name, content in files]},
        content_type="multipart/form-data",
    )


@pytest.fixture
def upload_folder(monkeypatch, tmp_path):
    """Temporary upload folder; the index and the summary are replaced with fakes."""
    calls = []
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(app_module, "rebuild_index", lambda: calls.append("rebuild"))
    monkeypatch.setattr(app_module, "summarize_pdf", lambda path: "Örnek özet.")
    return tmp_path, calls


def test_file_that_is_not_a_real_pdf_is_rejected_and_removed(client, upload_folder):
    folder, calls = upload_folder

    response = _upload(client, [("sahte.pdf", b"this is not a pdf")])

    assert response.status_code == 400
    assert "sahte.pdf" in response.get_data(as_text=True)
    assert "okunamadı" in response.get_data(as_text=True)
    assert list(folder.iterdir()) == []
    assert calls == []


def test_password_protected_pdf_is_rejected_and_removed(client, upload_folder, pdf_factory):
    folder, calls = upload_folder

    response = _upload(client, [("sifreli.pdf", pdf_factory(password="gizli"))])

    assert response.status_code == 400
    assert list(folder.iterdir()) == []
    assert calls == []


def test_one_unreadable_file_rejects_the_whole_upload(client, upload_folder, pdf_bytes):
    folder, calls = upload_folder

    response = _upload(client, [("iyi.pdf", pdf_bytes), ("bozuk.pdf", b"")])

    assert response.status_code == 400
    assert "bozuk.pdf" in response.get_data(as_text=True)
    assert list(folder.iterdir()) == []
    assert calls == []


def test_upload_works_again_after_a_rejected_file(client, upload_folder, pdf_bytes):
    folder, calls = upload_folder

    assert _upload(client, [("sahte.pdf", b"this is not a pdf")]).status_code == 400
    assert _upload(client, [("iyi.pdf", pdf_bytes)]).status_code == 302

    assert [path.name for path in folder.iterdir()] == ["iyi.pdf"]
    assert calls == ["rebuild"]


def test_too_large_upload_is_rejected_with_a_message(client, upload_folder, pdf_bytes, monkeypatch):
    folder, calls = upload_folder
    monkeypatch.setitem(app_module.app.config, "MAX_CONTENT_LENGTH", 1024)

    response = _upload(client, [("buyuk.pdf", pdf_bytes + b"%" * 5000)])

    assert response.status_code == 413
    assert "çok büyük" in response.get_data(as_text=True)
    assert list(folder.iterdir()) == []
    assert calls == []


def test_upload_size_limit_comes_from_config():
    assert app_module.app.config["MAX_CONTENT_LENGTH"] == config.MAX_UPLOAD_MB * 1024 * 1024


def test_upload_form_tells_the_browser_the_size_limit(client):
    html = client.get("/").get_data(as_text=True)
    assert f'data-max-mb="{config.MAX_UPLOAD_MB}"' in html


# --- page behaviour after an answer, and the page without the upload panel

def test_page_scrolls_to_a_database_answer(client, monkeypatch):
    def fake_answer(question, **kwargs):
        return {"route": "db", "answer": "Sonuç: 200", "sql": "SELECT 1;", "columns": ["n"], "rows": [[200]]}

    monkeypatch.setattr(app_module, "router_answer", fake_answer)

    html = client.post("/", data={"question": "Kaç müşterimiz var?"}).get_data(as_text=True)

    assert 'data-has-results="true"' in html
    assert 'data-has-results="false"' in client.get("/").get_data(as_text=True)


def test_guest_page_has_no_upload_form_and_script_does_not_need_it():
    guest = app_module.app.test_client()
    with guest.session_transaction() as session:
        session["user"] = {"id": 3, "username": "misafir", "role": "guest"}

    html = guest.get("/").get_data(as_text=True)
    script = (config.BASE_DIR / "static" / "app.js").read_text(encoding="utf-8")

    assert 'id="uploadForm"' not in html and 'id="searchForm"' in html
    # The upload code runs only when the form exists; the search code is set up on its own.
    assert "if (uploadForm) {" in script and "setupSearch();" in script
