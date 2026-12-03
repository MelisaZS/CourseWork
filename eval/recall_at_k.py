
"""Evaluate PDF retrieval using Recall@3.

Usage:
    python -m eval.recall_at_k --annotate
    python -m eval.recall_at_k

Gold pages must be manually verified before evaluation.
"""

import argparse
import json
import re
from pathlib import Path

import config

QUESTIONS_PATH = Path(__file__).with_name("retrieval_questions.json")
K = 3

STOPWORDS = {
    "hangi", "nasıl", "nedir", "nelerdir", "için",
    "göre", "olan", "olarak", "daha", "bir", "ve",
    "ile", "neden", "nasıl", "hangi", "etkiler",
}


def load_questions(path=QUESTIONS_PATH):
    with open(path, encoding="utf-8") as file:
        questions = json.load(file)

    if len(questions) != 20:
        raise ValueError("Recall@3 değerlendirmesi için 20 soru gerekli.")

    ids = [item["id"] for item in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("Soru ID'leri benzersiz olmalı.")

    return questions


def validate_labels(questions):
    missing = [
        str(item["id"])
        for item in questions
        if not isinstance(item.get("expected_page"), int)
        or item["expected_page"] < 1
    ]

    if missing:
        raise ValueError(
            "Doğru sayfası henüz belirlenmemiş sorular: "
            + ", ".join(missing)
            + "\nÖnce python -m eval.recall_at_k --annotate çalıştırın."
        )


def evaluate(questions, search_fn=None):
    """Measure whether the gold document page occurs in top 3."""
    validate_labels(questions)

    if search_fn is None:
        from rag.retriever import search as search_fn

    correct = 0
    details = []

    for item in questions:
        results = search_fn(item["question"], top_k=K)

        gold_source = item["source"]
        gold_page = item["expected_page"]

        matching_ranks = [
            rank
            for rank, match in enumerate(results, start=1)
            if match["source"] == gold_source
            and match["page"] == gold_page
        ]

        hit = bool(matching_ranks)

        if hit:
            correct += 1

        details.append({
            "id": item["id"],
            "question": item["question"],
            "source": gold_source,
            "expected_page": gold_page,
            "hit": hit,
            "rank": matching_ranks[0] if hit else None,
            "retrieved": [
                {
                    "source": result["source"],
                    "page": result["page"],
                    "score": result["score"],
                }
                for result in results
            ],
        })

    total = len(questions)

    return {
        "correct": correct,
        "total": total,
        "accuracy": round(correct / total * 100, 2),
        "rate": round(correct / total, 4),
        "details": details,
    }


def _tokens(text):
    return {
        word
        for word in re.findall(r"\w+", text.casefold())
        if len(word) > 3 and word not in STOPWORDS
    }


def _find_pdf(filename):
    for folder in (config.PDF_DIR, config.UPLOAD_DIR):
        path = folder / filename
        if path.is_file():
            return path

    raise FileNotFoundError(
        f"PDF bulunamadı: {filename}. "
        "Dosyanın data/pdfs veya uploads içinde olduğundan emin olun."
    )


def annotate_questions(path=QUESTIONS_PATH):
    """Interactively label the reference page of each question."""
    from pypdf import PdfReader

    questions = load_questions(path)
    cached_pages = {}

    for item in questions:
        if isinstance(item.get("expected_page"), int):
            continue

        source = item["source"]

        if source not in cached_pages:
            pdf_path = _find_pdf(source)
            reader = PdfReader(str(pdf_path))
            cached_pages[source] = [
                page.extract_text() or ""
                for page in reader.pages
            ]

        pages = cached_pages[source]
        question_tokens = _tokens(item["question"])

        ranked = sorted(
            (
                (
                    len(question_tokens & _tokens(text)),
                    number,
                    text,
                )
                for number, text in enumerate(pages, start=1)
            ),
            reverse=True,
        )

        print("\n" + "=" * 60)
        print(f"Soru #{item['id']}: {item['question']}")
        print(f"PDF: {source}")
        print(f"Toplam sayfa: {len(pages)}")
        print("\nOlası ilgili sayfalar (otomatik öneri):")

        for score, page_number, text in ranked[:5]:
            excerpt = " ".join(text.split())[:220]
            print(
                f"\nSayfa {page_number} "
                f"| Kelime eşleşmesi: {score}"
            )
            print(excerpt or "[Metin çıkarılamadı]")

        while True:
            choice = input(
                "\nDoğru sayfa numarası "
                "(sayfayı görmek için p5, geçmek için s): "
            ).strip().lower()

            if choice == "s":
                print("Soru şimdilik etiketsiz bırakıldı.")
                break

            if choice.startswith("p") and choice[1:].isdigit():
                number = int(choice[1:])
                if 1 <= number <= len(pages):
                    print("\n" + pages[number - 1][:2500])
                else:
                    print("Geçersiz sayfa.")
                continue

            if choice.isdigit():
                number = int(choice)

                if 1 <= number <= len(pages):
                    item["expected_page"] = number

                    path.write_text(
                        json.dumps(
                            questions,
                            ensure_ascii=False,
                            indent=2,
                        ) + "\n",
                        encoding="utf-8",
                    )
                    print(f"Kaydedildi: sayfa {number}")
                    break

            print("Geçerli bir sayfa numarası girin.")

    remaining = sum(
        not isinstance(item.get("expected_page"), int)
        for item in questions
    )

    print(f"\nEtiketlenmemiş soru sayısı: {remaining}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--annotate",
        action="store_true",
        help="PDF sorularına doğru sayfa numarası ata.",
    )
    args = parser.parse_args()

    if args.annotate:
        annotate_questions()
        return

    result = evaluate(load_questions())

    print(
        f"Recall@3: {result['correct']}/{result['total']} "
        f"= %{result['accuracy']}"
    )

    for item in result["details"]:
        status = "PASS" if item["hit"] else "FAIL"
        print(
            f"{status} | Soru #{item['id']} "
            f"| Beklenen sayfa: {item['expected_page']} "
            f"| Rank: {item['rank']}"
        )


if __name__ == "__main__":
    main()
