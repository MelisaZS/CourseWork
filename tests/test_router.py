
"""Tests for LLM router and source dispatching."""

import agent.router as router


def test_prompt_contains_examples_and_rules():
    prompt = router.build_route_prompt("Kaç müşterimiz var?")

    assert "db" in prompt
    assert "doc" in prompt
    assert "web" in prompt
    assert "Kaç müşterimiz var?" in prompt
    assert "Yalnızca db, doc veya web yaz" in prompt


def test_route_db(monkeypatch):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: "db")

    assert router.route("Kaç müşterimiz var?") == "db"


def test_route_doc(monkeypatch):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: "doc")

    assert router.route("PDF'te Scrum nedir?") == "doc"


def test_route_web(monkeypatch):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: " WEB ")

    assert router.route("Bugün dolar kaç TL?") == "web"


def test_invalid_llm_response_defaults_to_doc(monkeypatch):
    monkeypatch.setattr(
        router,
        "ask_llm",
        lambda prompt, **kwargs: "Bence veritabanını kullanmalısın.",
    )

    assert router.route("Kaç müşteri var?") == "doc"


def test_empty_question_defaults_to_doc(monkeypatch):
    def unexpected_llm(prompt, **kwargs):
        raise AssertionError("LLM should not be called")

    monkeypatch.setattr(router, "ask_llm", unexpected_llm)

    assert router.route("   ") == "doc"


def test_answer_routes_to_database(monkeypatch):
    monkeypatch.setattr(router, "route", lambda question: "db")

    def fake_db(question):
        assert question == "Kaç müşterimiz var?"
        return {
            "answer": "Sonuç: 200",
            "sql": "SELECT COUNT(*) FROM customers;",
            "columns": ["count"],
            "rows": [[200]],
        }

    monkeypatch.setattr(router, "answer_from_db", fake_db)

    result = router.answer("Kaç müşterimiz var?")

    assert result["route"] == "db"
    assert result["answer"] == "Sonuç: 200"
    assert result["rows"] == [[200]]
    assert result["sources"] == []


def test_answer_routes_to_documents(monkeypatch):
    monkeypatch.setattr(router, "route", lambda question: "doc")

    def fake_docs(question, *, include_matches=False):
        assert question == "PDF'te Scrum nedir?"
        assert include_matches is True

        return {
            "answer": "Scrum çevik bir geliştirme yaklaşımıdır.",
            "sources": [{"source": "example.pdf", "page": 3}],
            "matches": [
                {
                    "text": "Scrum hakkında metin",
                    "source": "example.pdf",
                    "page": 3,
                    "score": 0.95,
                }
            ],
        }

    monkeypatch.setattr(router, "answer_from_docs", fake_docs)

    result = router.answer("PDF'te Scrum nedir?")

    assert result["route"] == "doc"
    assert result["sources"][0]["page"] == 3
    assert result["matches"][0]["score"] == 0.95


def test_answer_routes_to_web(monkeypatch):
    monkeypatch.setattr(router, "route", lambda question: "web")

    def fake_web(question):
        assert question == "Bugün dolar kaç TL?"
        return {
            "answer": "Güncel arama bilgisi.",
            "sources": ["https://example.com"],
        }

    monkeypatch.setattr(router, "answer_from_web", fake_web)

    result = router.answer("Bugün dolar kaç TL?")

    assert result["route"] == "web"
    assert result["answer"] == "Güncel arama bilgisi."
    assert result["sources"] == ["https://example.com"]


def test_route_db_with_period(monkeypatch):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: "db.")

    assert router.route("Kaç müşterimiz var?") == "db"


def test_route_web_with_prefix(monkeypatch):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: "Rota: web")

    assert router.route("Bugün dolar kaç TL?") == "web"


def test_route_db_with_quotes(monkeypatch):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: '"db"')

    assert router.route("En çok sipariş veren müşteri kim?") == "db"


def test_route_db_with_explanation(monkeypatch):
    monkeypatch.setattr(
        router,
        "ask_llm",
        lambda prompt, **kwargs: "db\n\nÇünkü soru müşterilerle ilgili.",
    )

    assert router.route("Kaç müşterimiz var?") == "db"


def test_pdf_question_skips_llm(monkeypatch):
    def unexpected_llm(prompt, **kwargs):
        raise AssertionError("PDF question must not call LLM")

    monkeypatch.setattr(router, "ask_llm", unexpected_llm)

    question = "PDF'e göre Transformer mimarisi hangi yıl geliştirildi?"

    assert router.route(question) == "doc"


def test_belge_question_skips_llm(monkeypatch):
    def unexpected_llm(prompt, **kwargs):
        raise AssertionError("Document question must not call LLM")

    monkeypatch.setattr(router, "ask_llm", unexpected_llm)

    question = "Belgede iade süresi kaç gün?"

    assert router.route(question) == "doc"


def test_other_document_keywords_skip_llm(monkeypatch):
    def unexpected_llm(prompt, **kwargs):
        raise AssertionError("Document keyword must not call LLM")

    monkeypatch.setattr(router, "ask_llm", unexpected_llm)

    questions = [
        "Dokümanda Scrum nasıl anlatılıyor?",
        "Dokuman içinde kaç bölüm var?",
        "Dosyada hangi bilgiler bulunuyor?",
        "Dosyaya göre sonuç nedir?",
    ]

    for question in questions:
        assert router.route(question) == "doc"


def test_route_passes_temperature_zero(monkeypatch):
    calls = []

    def fake_llm(prompt, **kwargs):
        calls.append({
            "prompt": prompt,
            "temperature": kwargs.get("temperature"),
            "max_tokens": kwargs.get("max_tokens"),
        })
        return "web"

    monkeypatch.setattr(router, "ask_llm", fake_llm)

    question = "Bugün dolar kaç TL?"

    result = router.route(question)

    assert result == "web"
    assert len(calls) == 1
    assert question in calls[0]["prompt"]
    assert calls[0]["temperature"] == 0
    # A 10-token limit cut the answer before the route word (accuracy fell to 36.7%)
    assert calls[0]["max_tokens"] is None


def test_default_route_is_logged_when_llm_is_unreachable(monkeypatch, caplog):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: router.OLLAMA_ERROR)

    with caplog.at_level("WARNING", logger="agent.router"):
        assert router.route("Bugün dolar kaç TL?") == "doc"

    assert "LLM'e ulaşılamadı" in caplog.text


def test_default_route_is_logged_with_raw_answer_when_no_route_word(monkeypatch, caplog):
    monkeypatch.setattr(
        router,
        "ask_llm",
        lambda prompt, **kwargs: "Bu soruya internetten bakmak gerekir.",
    )

    with caplog.at_level("WARNING", logger="agent.router"):
        assert router.route("Bugün dolar kaç TL?") == "doc"

    assert "rota bulunamadı" in caplog.text
    assert "internetten bakmak" in caplog.text


def test_clear_route_is_not_logged(monkeypatch, caplog):
    monkeypatch.setattr(router, "ask_llm", lambda prompt, **kwargs: "web")

    with caplog.at_level("WARNING", logger="agent.router"):
        assert router.route("Bugün dolar kaç TL?") == "web"

    assert caplog.text == ""


def test_route_asks_again_when_first_answer_has_no_route_word(monkeypatch):
    prompts = []

    def fake_llm(prompt, **kwargs):
        prompts.append(prompt)
        return "Dolar 6.50 TL." if len(prompts) == 1 else "web"

    monkeypatch.setattr(router, "ask_llm", fake_llm)

    assert router.route("Bugün dolar kaç TL?") == "web"
    assert len(prompts) == 2
    assert prompts[0].endswith("Rota:")
    assert prompts[1].endswith(router.RETRY_LINE)


def test_route_asks_only_twice_before_using_the_default(monkeypatch, caplog):
    calls = []

    def fake_llm(prompt, **kwargs):
        calls.append(prompt)
        return "Dolar 6.50 TL."

    monkeypatch.setattr(router, "ask_llm", fake_llm)

    with caplog.at_level("WARNING", logger="agent.router"):
        assert router.route("Bugün dolar kaç TL?") == "doc"

    assert len(calls) == 2
    assert "rota bulunamadı" in caplog.text


def test_clear_route_needs_a_single_llm_call(monkeypatch):
    calls = []

    def fake_llm(prompt, **kwargs):
        calls.append(prompt)
        return "db"

    monkeypatch.setattr(router, "ask_llm", fake_llm)

    assert router.route("Kaç müşterimiz var?") == "db"
    assert len(calls) == 1
