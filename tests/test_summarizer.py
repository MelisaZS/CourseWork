import json

import config
from agent import summarizer


def test_summarize_pdf_saves_and_reuses_summary(monkeypatch, tmp_path):
    pdf = tmp_path / "example.pdf"
    pdf.write_bytes(b"same PDF content")
    copy = tmp_path / "renamed.pdf"
    copy.write_bytes(pdf.read_bytes())
    cache = tmp_path / "data" / "summaries.json"
    calls = []

    class FakePage:
        def extract_text(self):
            return "PDF'in ilk sayfasındaki örnek metin."

    class FakeReader:
        def __init__(self, stream):
            self.pages = [FakePage()]

    def fake_llm(prompt, *, temperature=None, max_tokens=400, repeat_penalty=None):
        assert temperature == 0.2
        assert repeat_penalty == 1.1
        assert "PDF'in ilk sayfasındaki örnek metin." in prompt
        assert max_tokens == 450
        calls.append(prompt)
        return "Örnek özet."

    monkeypatch.setattr(config, "SUMMARIES_PATH", cache)
    monkeypatch.setattr(summarizer, "PdfReader", FakeReader)
    monkeypatch.setattr(summarizer, "ask_llm", fake_llm)

    assert summarizer.summarize_pdf(pdf) == "Örnek özet."
    assert list(json.loads(cache.read_text(encoding="utf-8")).values()) == [
        "Örnek özet."
    ]
    assert summarizer.summarize_pdf(copy) == "Örnek özet."
    assert len(calls) == 1


def test_summarize_pdf_removes_repeated_sentences(monkeypatch, tmp_path):
    pdf = tmp_path / "repeated.pdf"
    pdf.write_bytes(b"PDF test content")
    cache = tmp_path / "data" / "summaries.json"

    class FakePage:
        def extract_text(self):
            return "Test PDF içeriği."

    class FakeReader:
        def __init__(self, stream):
            self.pages = [FakePage()]

    repeated_sentence = "Bu cümle tekrar ediyor."
    llm_answer = (
        " ".join([repeated_sentence] * 20)
        + " İkinci cümle. Üçüncü cümle. Dördüncü cümle. "
        "Beşinci cümle. Altıncı cümle. Yedinci cümle."
    )

    def fake_llm(prompt, *, temperature=None, max_tokens=400, repeat_penalty=None):
        assert temperature == 0.2
        assert repeat_penalty == 1.1
        assert max_tokens == 450
        return llm_answer

    monkeypatch.setattr(config, "SUMMARIES_PATH", cache)
    monkeypatch.setattr(summarizer, "PdfReader", FakeReader)
    monkeypatch.setattr(summarizer, "ask_llm", fake_llm)

    summary = summarizer.summarize_pdf(pdf)

    expected = (
        "Bu cümle tekrar ediyor. "
        "İkinci cümle. Üçüncü cümle. Dördüncü cümle. "
        "Beşinci cümle. Altıncı cümle."
    )

    assert summary == expected
    assert summary.count(repeated_sentence) == 1
    assert len(summary.split(". ")) <= 6

    saved = json.loads(cache.read_text(encoding="utf-8"))
    assert list(saved.values()) == [expected]

    assert summarizer.summarize_pdf(pdf) == expected


def test_summary_prompt_asks_for_faithful_turkish_summary(monkeypatch, tmp_path):
    """The model must cover the whole text, add nothing that is not in it and answer in Turkish."""
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"content")
    prompts = []

    class FakePage:
        def extract_text(self):
            return "Kaynak metin."

    class FakeReader:
        def __init__(self, stream):
            self.pages = [FakePage()]

    def fake_llm(prompt, **kwargs):
        prompts.append(prompt)
        return "Özet cümlesi."

    monkeypatch.setattr(config, "SUMMARIES_PATH", tmp_path / "summaries.json")
    monkeypatch.setattr(summarizer, "PdfReader", FakeReader)
    monkeypatch.setattr(summarizer, "ask_llm", fake_llm)

    summarizer.summarize_pdf(pdf)

    assert "Metnin tamamını kapsa" in prompts[0]
    assert "metinde olmayan isim" in prompts[0]
    assert "tamamen Türkçe" in prompts[0]


def _fake_pdf(monkeypatch, tmp_path, llm_answer):
    pdf = tmp_path / "stuck.pdf"
    pdf.write_bytes(b"PDF test content")
    cache = tmp_path / "data" / "summaries.json"

    class FakePage:
        def extract_text(self):
            return "Test PDF içeriği."

    class FakeReader:
        def __init__(self, stream):
            self.pages = [FakePage()]

    monkeypatch.setattr(config, "SUMMARIES_PATH", cache)
    monkeypatch.setattr(summarizer, "PdfReader", FakeReader)
    monkeypatch.setattr(summarizer, "ask_llm", lambda prompt, **kwargs: llm_answer)
    return pdf, cache


def test_is_stuck_finds_a_phrase_repeated_inside_one_sentence():
    stuck = "dizi çok büyük bir başarı, " * 5
    assert summarizer._is_stuck(stuck)
    assert not summarizer._is_stuck("Dizi ilk gün 25 milyon izleyiciye ulaştı.")


def test_stuck_sentence_is_dropped_from_the_summary(monkeypatch, tmp_path):
    stuck = "Dizi " + "çok büyük bir başarı, " * 6 + "oldu."
    pdf, _ = _fake_pdf(monkeypatch, tmp_path, f"Birinci cümle. {stuck} Üçüncü cümle.")

    assert summarizer.summarize_pdf(pdf) == "Birinci cümle. Üçüncü cümle."


def test_summary_with_only_a_stuck_sentence_is_not_saved(monkeypatch, tmp_path):
    stuck = "Dizi " + "çok büyük bir başarı, " * 30
    pdf, cache = _fake_pdf(monkeypatch, tmp_path, stuck)

    assert summarizer.summarize_pdf(pdf) == summarizer.OLLAMA_ERROR
    assert not cache.exists()
