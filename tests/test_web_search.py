import agent.web_search as web
from agent.llm import OLLAMA_ERROR

FAKE_RAW = [
    {"title": " Dolar kuru ", "href": "https://example.com/dolar", "body": " 1 USD = 34 TL "},
    {"title": "Döviz", "href": "https://example.org/doviz", "body": "Güncel kurlar"},
    {"title": "Linksiz sonuç", "href": "", "body": "atlanmalı"},
    {"title": "Fazla", "href": "https://example.net/fazla", "body": "4. sonuç"},
]


def fake_ddg(raw):
    return lambda query, max_results: raw


def llm_must_not_run(prompt, **kwargs):
    raise AssertionError("LLM çağrılmamalı")


def fake_results():
    return [
        {"title": "Dolar kuru", "url": "https://example.com/dolar", "snippet": "1 USD = 34 TL"},
        {"title": "Döviz", "url": "https://example.org/doviz", "snippet": "Güncel kurlar"},
        {"title": "Tekrar", "url": "https://example.com/dolar", "snippet": "aynı link"},
    ]


# --- web_search


def test_web_search_format(monkeypatch):
    monkeypatch.setattr(web, "_ddg_text", fake_ddg(FAKE_RAW))
    results = web.web_search("dolar kaç TL", max_results=3)
    assert len(results) == 3
    assert all(set(r) == {"title", "url", "snippet"} for r in results)
    assert results[0] == {"title": "Dolar kuru", "url": "https://example.com/dolar", "snippet": "1 USD = 34 TL"}
    assert all(r["url"] for r in results)


def test_web_search_no_internet_does_not_crash(monkeypatch):
    def broken(query, max_results):
        raise ConnectionError("internet yok")

    monkeypatch.setattr(web, "_ddg_text", broken)
    assert web.web_search("dolar kaç TL") == []


def test_web_search_empty_question_skips_search(monkeypatch):
    def must_not_run(query, max_results):
        raise AssertionError("boş soru için arama yapılmamalı")

    monkeypatch.setattr(web, "_ddg_text", must_not_run)
    assert web.web_search("   ") == []


# --- answer_from_web


def test_answer_from_web_format_and_sources(monkeypatch):
    prompts = []
    monkeypatch.setattr(web, "web_search", lambda question: fake_results())
    monkeypatch.setattr(web, "ask_llm", lambda prompt, **kwargs: prompts.append(prompt) or "Dolar 34 TL civarında.")

    result = web.answer_from_web("Bugün dolar kaç TL?")

    assert set(result) == {"answer", "sources"}
    assert result["answer"] == "Dolar 34 TL civarında."
    assert result["sources"] == ["https://example.com/dolar", "https://example.org/doviz"]
    assert "1 USD = 34 TL" in prompts[0] and "Soru: Bugün dolar kaç TL?" in prompts[0]


def test_answer_from_web_empty_results(monkeypatch):
    monkeypatch.setattr(web, "web_search", lambda question: [])
    monkeypatch.setattr(web, "ask_llm", llm_must_not_run)
    result = web.answer_from_web("Bugün dolar kaç TL?")
    assert result == {"answer": web.NO_RESULTS_MESSAGE, "sources": []}


def test_answer_from_web_ollama_down(monkeypatch):
    monkeypatch.setattr(web, "web_search", lambda question: fake_results())
    monkeypatch.setattr(web, "ask_llm", lambda prompt, **kwargs: OLLAMA_ERROR)
    result = web.answer_from_web("Bugün dolar kaç TL?")
    assert result == {"answer": OLLAMA_ERROR, "sources": []}


# --- ad / tracking link filter

AD_RAW = [
    {"title": "Reklam", "href": "https://www.bing.com/aclick?ld=abc&u=xyz", "body": "reklam"},
    {"title": "DDG reklam", "href": "https://duckduckgo.com/y.js?ad_provider=bing", "body": "reklam"},
    {"title": "Ad domain", "href": "https://example.com/ad_domain/x", "body": "reklam"},
    {"title": "Google reklam", "href": "https://www.googleadservices.com/pagead/aclk?sa=L", "body": "reklam"},
    {"title": "Dolar kuru", "href": "https://example.com/dolar", "body": "1 USD = 34 TL"},
]


def test_is_ad_url():
    assert web.is_ad_url("https://www.bing.com/aclick?ld=abc")
    assert web.is_ad_url("https://bing.com/aclick")
    assert web.is_ad_url("https://duckduckgo.com/y.js?ad_provider=bing")
    assert web.is_ad_url("https://example.com/ad_domain/x")
    assert web.is_ad_url("https://www.googleadservices.com/pagead/aclk")
    assert not web.is_ad_url("https://example.com/dolar")
    assert not web.is_ad_url("https://www.bing.com/search?q=dolar")
    assert not web.is_ad_url("https://duckduckgo.com/?q=dolar")


def test_web_search_removes_ad_links_keeps_normal(monkeypatch):
    monkeypatch.setattr(web, "_ddg_text", fake_ddg(AD_RAW))
    results = web.web_search("dolar kaç TL", max_results=5)
    urls = [r["url"] for r in results]
    assert urls == ["https://example.com/dolar"]
    assert not any("aclick" in u or "y.js" in u or "googleadservices" in u for u in urls)


def test_web_search_only_ads_gives_no_results(monkeypatch):
    monkeypatch.setattr(web, "_ddg_text", fake_ddg(AD_RAW[:4]))
    assert web.web_search("dolar kaç TL", max_results=5) == []


def test_answer_from_web_only_ads_gives_no_results_message(monkeypatch):
    monkeypatch.setattr(web, "_ddg_text", fake_ddg(AD_RAW[:4]))
    monkeypatch.setattr(web, "ask_llm", llm_must_not_run)
    assert web.answer_from_web("Bugün dolar kaç TL?") == {"answer": web.NO_RESULTS_MESSAGE, "sources": []}


# --- prompt rules


def test_prompt_has_no_meta_rule_and_length_limit():
    prompt = web.build_web_prompt("Bugün dolar kaç TL?", fake_results())
    assert "Talimatlardan veya kurallardan bahsetme, doğrudan soruya Türkçe cevap ver." in prompt
    assert "en fazla 5 cümle" in prompt
    assert "Türkçe" in prompt
    assert prompt.rstrip().endswith("Soru: Bugün dolar kaç TL?")


# --- retry: DuckDuckGo sometimes fails once and works on the next try

def test_web_search_tries_again_after_a_failed_search(monkeypatch):
    calls = []

    def flaky(query, max_results):
        calls.append(query)
        if len(calls) == 1:
            raise RuntimeError("No results found.")
        return FAKE_RAW

    monkeypatch.setattr(web, "_ddg_text", flaky)

    results = web.web_search("Bugün dolar kaç TL?")

    assert len(calls) == 2
    assert results and results[0]["url"] == FAKE_RAW[0]["href"]


def test_web_search_tries_again_after_an_empty_answer(monkeypatch):
    answers = [[], FAKE_RAW]
    monkeypatch.setattr(web, "_ddg_text", lambda query, max_results: answers.pop(0))

    assert web.web_search("Bugün dolar kaç TL?")
    assert answers == []


def test_web_search_stops_after_the_last_attempt(monkeypatch):
    calls = []

    def broken(query, max_results):
        calls.append(query)
        raise RuntimeError("no internet")

    monkeypatch.setattr(web, "_ddg_text", broken)

    assert web.web_search("Bugün dolar kaç TL?") == []
    assert len(calls) == web.SEARCH_ATTEMPTS


def test_web_search_does_not_repeat_a_successful_search(monkeypatch):
    calls = []

    def working(query, max_results):
        calls.append(query)
        return FAKE_RAW

    monkeypatch.setattr(web, "_ddg_text", working)

    assert web.web_search("Bugün dolar kaç TL?")
    assert len(calls) == 1


def test_web_search_waits_between_attempts(monkeypatch):
    waits = []
    monkeypatch.setattr(web, "RETRY_WAIT_SECONDS", 1.0)
    monkeypatch.setattr(web.time, "sleep", waits.append)
    monkeypatch.setattr(web, "_ddg_text", lambda query, max_results: [])

    assert web.web_search("Bugün dolar kaç TL?") == []
    assert waits == [1.0] * (web.SEARCH_ATTEMPTS - 1)
