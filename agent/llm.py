import requests

import config

OLLAMA_ERROR = (
    "Ollama'dan cevap alınamadı. Ollama'nın çalıştığını ve modelin kurulu "
    "olduğunu kontrol edin."
)


def ask_llm(prompt, temperature=None, max_tokens=400, repeat_penalty=None):
    """Send a prompt to the local LLM and return its answer text.

    repeat_penalty is off by default: it punishes words that already appear in the
    prompt, which breaks routing ("db/doc/web") and SQL (table and column names).
    Only free-text tasks such as summaries should pass it.
    """
    options = {"num_predict": max_tokens}

    if temperature is not None:
        options["temperature"] = temperature
    if repeat_penalty is not None:
        options["repeat_penalty"] = repeat_penalty

    try:
        response = requests.post(
            f"{config.OLLAMA_URL.rstrip('/')}/api/generate",
            json={
                "model": config.OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": options,
            },
            timeout=(5, 120),
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        return OLLAMA_ERROR

    answer = payload.get("response") if isinstance(payload, dict) else None
    return answer.strip() if isinstance(answer, str) and answer.strip() else OLLAMA_ERROR
