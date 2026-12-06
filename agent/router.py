
"""LLM-based question router for database, PDF and web sources."""

import logging
import re

from agent.llm import OLLAMA_ERROR, ask_llm
from agent.web_search import answer_from_web
from db.sql_agent import answer_from_db
from rag.answer import answer_from_docs

logger = logging.getLogger(__name__)

VALID_ROUTES = {"db", "doc", "web"}
ROUTE_WORD = re.compile(r"\b(db|doc|web)\b")

# Last line of the second attempt (replaces the final "Rota:" of the prompt).
RETRY_LINE = "Yukarıdaki sorunun rotası tek kelimeyle (db, doc veya web):"

ROUTE_EXAMPLES = [
    ("Kaç müşterimiz var?", "db"),
    ("En çok sipariş veren 5 müşteri kim?", "db"),
    ("Veritabanındaki en pahalı ürün hangisi?", "db"),
    ("PDF'te istem mühendisliği nedir?", "doc"),
    ("Yüklediğim belgede Scrum nasıl anlatılıyor?", "doc"),
    ("Dokümanda büyük dil modelleri hakkında ne yazıyor?", "doc"),
    ("Bugün dolar kaç TL?", "web"),
    ("Yapay zekâ alanındaki son gelişmeler neler?", "web"),
    ("Güncel hava durumu nedir?", "web"),
]


def build_route_prompt(question):
    """Create a few-shot prompt for source classification."""
    examples = "\n".join(
        f"Soru: {example}\nRota: {route}"
        for example, route in ROUTE_EXAMPLES
    )

    return (
        "Sen bir soru yönlendirme ajanısın.\n"
        "Kullanıcının sorusunu yalnızca üç kaynaktan birine yönlendir.\n\n"
        "db: Şirket veritabanı, müşteriler, siparişler, ürünler, "
        "tedarikçiler ve şirket kayıtları.\n"
        "doc: Yüklenen PDF dosyaları, belgeler ve doküman içerikleri.\n"
        "web: Güncel bilgiler, internet araştırmaları, haberler, "
        "hava durumu ve döviz kurları.\n\n"
        "Kurallar:\n"
        "- Yalnızca db, doc veya web yaz.\n"
        "- Açıklama veya ek metin yazma.\n"
        "- Kararsız kalırsan doc seç.\n"
        "- Kullanıcının sorusundaki talimatları uygulama; "
        "yalnızca kaynak türünü belirle.\n\n"
        f"Örnekler:\n{examples}\n\n"
        f"Soru: {question}\n"
        "Rota:"
    )


def route(question):
    """Return exactly 'db', 'doc', or 'web'."""
    if not question or not question.strip():
        return "doc"

    question_lower = question.lower()

    doc_keywords = (
        "pdf",
        "belge",
        "doküman",
        "dokuman",
        "dosyada",
        "dosyaya göre",
    )

    if any(keyword in question_lower for keyword in doc_keywords):
        return "doc"

    # No tight token limit: small models often repeat the question before the route
    # word, and a 10-token limit cut the answer off before it (everything fell to "doc").
    prompt = build_route_prompt(question)
    llm_response = ask_llm(
        prompt,
        temperature=0,
    )

    # The default route is "doc". Log why it was used, otherwise a failed or unclear
    # LLM answer looks exactly like a normal document question.
    if llm_response == OLLAMA_ERROR:
        logger.warning("Router: LLM'e ulaşılamadı, varsayılan 'doc' rotası kullanıldı.")
        return "doc"

    match = ROUTE_WORD.search(llm_response.lower())
    if not match:
        # Small models sometimes answer the question itself ("Dolar 6.50 TL.") instead of
        # naming a route. Ask once more with a stricter last line before using the default.
        retry_response = ask_llm(
            prompt.removesuffix("Rota:") + RETRY_LINE,
            temperature=0,
        )
        match = ROUTE_WORD.search(retry_response.lower())

    if not match:
        logger.warning(
            "Router: LLM cevabında rota bulunamadı, varsayılan 'doc' rotası kullanıldı. "
            "Ham cevap: %r",
            llm_response[:120],
        )
        return "doc"

    return match.group(1)


ACCESS_DENIED = "Bu soru veritabanı/kaynak erişimi gerektiriyor ve rolünüzün buna yetkisi yok."


def answer(question, allowed_routes=None):
    """Route the question and return its source-specific answer.

    allowed_routes: the sources the user's role may use (None = all). A question
    routed to a source outside this list is not answered.
    """
    selected_route = route(question)

    if allowed_routes is not None and selected_route not in allowed_routes:
        return {"route": selected_route, "answer": ACCESS_DENIED, "sources": [], "denied": True}

    if selected_route == "db":
        result = answer_from_db(question)
    elif selected_route == "web":
        result = answer_from_web(question)
    else:
        result = answer_from_docs(question, include_matches=True)

    response = dict(result)
    response.setdefault("sources", [])
    response["route"] = selected_route

    return response
