import config
from rag import pdf_loader
from rag.pdf_loader import chunk_pages, is_readable_pdf, load_pdfs, read_pdf_pages


def test_chunks_keep_source_and_page():
    pages = [{"page": 1, "text": "a " * 50}, {"page": 2, "text": "b " * 50}]
    chunks = chunk_pages(pages, source="test.pdf", chunk_size=20, overlap=5)
    assert chunks
    assert all(c["source"] == "test.pdf" for c in chunks)
    assert {c["page"] for c in chunks} == {1, 2}


def test_chunks_do_not_cross_pages():
    pages = [{"page": 1, "text": "a " * 10}, {"page": 2, "text": "b " * 10}]
    chunks = chunk_pages(pages, source="x.pdf", chunk_size=50, overlap=5)
    assert len(chunks) == 2
    assert "b" not in chunks[0]["text"]


def test_chunk_size_and_overlap():
    words = [f"w{i}" for i in range(100)]
    pages = [{"page": 1, "text": " ".join(words)}]
    chunks = chunk_pages(pages, source="x.pdf", chunk_size=30, overlap=10)
    assert all(len(c["text"].split()) <= 30 for c in chunks)
    # Last 10 words of a chunk are the first 10 words of the next one
    assert chunks[0]["text"].split()[-10:] == chunks[1]["text"].split()[:10]
    # No word is lost at the end
    assert chunks[-1]["text"].split()[-1] == "w99"


def test_load_example_pdf():
    chunks = load_pdfs(config.PDF_DIR)
    assert len(chunks) > 0
    assert chunks[0]["source"] == "example.pdf"
    assert chunks[0]["page"] >= 1


# --- unreadable files (broken, not a PDF, password-protected)

def test_is_readable_pdf_accepts_a_real_pdf(tmp_path, pdf_bytes):
    path = tmp_path / "ok.pdf"
    path.write_bytes(pdf_bytes)
    assert is_readable_pdf(path)


def test_is_readable_pdf_rejects_broken_and_protected_files(tmp_path, pdf_factory):
    cases = {
        "text.pdf": b"this is not a pdf",
        "empty.pdf": b"",
        "protected.pdf": pdf_factory(password="gizli"),
    }
    for name, content in cases.items():
        path = tmp_path / name
        path.write_bytes(content)
        assert not is_readable_pdf(path), name


def test_pdf_protected_with_an_empty_password_is_readable(tmp_path, pdf_factory):
    path = tmp_path / "open.pdf"
    path.write_bytes(pdf_factory(password=""))
    assert is_readable_pdf(path)
    assert read_pdf_pages(path) == []  # one blank page, no text


def test_load_pdfs_skips_unreadable_files(tmp_path, pdf_bytes, pdf_factory, monkeypatch, caplog):
    (tmp_path / "a_broken.pdf").write_bytes(b"this is not a pdf")
    (tmp_path / "b_protected.pdf").write_bytes(pdf_factory(password="gizli"))
    (tmp_path / "c_good.pdf").write_bytes(pdf_bytes)
    monkeypatch.setattr(
        pdf_loader,
        "read_pdf_pages",
        lambda path, real=pdf_loader.read_pdf_pages: (
            [{"page": 1, "text": "merhaba dünya"}] if path.name == "c_good.pdf" else real(path)
        ),
    )

    with caplog.at_level("WARNING", logger="rag.pdf_loader"):
        chunks = load_pdfs(tmp_path)

    assert [chunk["source"] for chunk in chunks] == ["c_good.pdf"]
    assert "a_broken.pdf" in caplog.text and "b_protected.pdf" in caplog.text
