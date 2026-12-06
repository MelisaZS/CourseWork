"""Prepares everything the app needs, then starts it with app.py.

Docker runs this on every start (see Dockerfile); it can also be used without Docker:
    python startup.py

Steps (each one is skipped when it is already done, so restarts are fast):
1. Wait until Ollama answers and download the LLM model if it is missing.
2. Build the PDF index if data/index.json does not exist (rag.indexer.rebuild_index).
3. Create and fill the company database if it does not exist (db/seed.py).
   Phone and TC numbers are encrypted only when FERNET_KEY is set; a warning is printed if it is not.
4. Create the demo accounts if there are no users yet (set CREATE_DEMO_USERS=0 to skip).
5. Start the Flask app: python app.py
"""

import json
import os
import sqlite3
import sys
import time

import requests

import config

# Ollama may need a while to start (first start in Docker, slow computers)
OLLAMA_WAIT_SECONDS = 120


def log(message):
    print(f"[startup] {message}", flush=True)


def _ollama(path):
    return f"{config.OLLAMA_URL.rstrip('/')}{path}"


def wait_for_ollama(timeout=OLLAMA_WAIT_SECONDS, sleep=time.sleep, clock=time.monotonic):
    """Return True as soon as Ollama answers, False if it does not answer within `timeout` seconds."""
    deadline = clock() + timeout
    while True:
        try:
            requests.get(_ollama("/api/tags"), timeout=5).raise_for_status()
            return True
        except requests.RequestException:
            if clock() >= deadline:
                return False
            sleep(2)


def installed_models():
    """Model names Ollama already has, e.g. ["llama3.2:latest"]."""
    response = requests.get(_ollama("/api/tags"), timeout=10)
    response.raise_for_status()
    return [m.get("name", "") for m in response.json().get("models", [])]


def has_model(names, wanted):
    """'llama3.2' matches 'llama3.2:latest'; 'llama3.2:1b' must match exactly."""
    return any(name == wanted or name.split(":")[0] == wanted for name in names)


def ensure_model(model=None):
    """Download the LLM model into Ollama if it is not there yet. Returns True if the model is ready."""
    model = model or config.OLLAMA_MODEL
    try:
        if has_model(installed_models(), model):
            log(f"Ollama modeli hazır: {model}")
            return True

        log(f"Ollama modeli indiriliyor: {model} (ilk seferde birkaç dakika sürer)")
        status, last_status, last_percent = "", None, -10
        pull = requests.post(
            _ollama("/api/pull"), json={"model": model, "stream": True}, stream=True, timeout=(10, 600)
        )
        with pull as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if "error" in event:
                    log(f"Model indirilemedi: {event['error']}")
                    return False
                status = event.get("status", "")
                if event.get("total") and event.get("completed") is not None:
                    percent = int(100 * event["completed"] / event["total"])
                    if percent >= last_percent + 10:  # print every 10%
                        log(f"  {status}: %{percent}")
                        last_percent = percent
                elif status != last_status:
                    log(f"  {status}")
                last_status = status
        ready = status == "success"
        log("Model indirildi." if ready else "Model indirme tamamlanmadı.")
        return ready
    except (requests.RequestException, ValueError) as error:
        log(f"Model kontrol edilemedi ({error}). Uygulama açılacak ama LLM cevapları çalışmayabilir.")
        return False


def ensure_index(rebuild=None):
    """Build the PDF index if it does not exist. Returns True if it was built now."""
    if config.INDEX_PATH.exists():
        log(f"PDF index'i hazır: {config.INDEX_PATH}")
        return False
    if rebuild is None:
        from rag.indexer import rebuild_index as rebuild  # loads the embedding model only when needed
    log("PDF index'i oluşturuluyor (ilk seferde arama modeli indirilir)...")
    index = rebuild()
    log(f"Index hazır: {len(index['chunks'])} parça")
    return True


COUNT_SQL = {
    "customers": "SELECT COUNT(*) FROM customers",
    "users": "SELECT COUNT(*) FROM users",
}


def _count_rows(table):
    """Row count of a table, or None if the database or table does not exist."""
    if not config.DB_PATH.exists():
        return None
    conn = sqlite3.connect(config.DB_PATH)
    try:
        return conn.execute(COUNT_SQL[table]).fetchone()[0]
    except sqlite3.OperationalError:
        return None
    finally:
        conn.close()


def ensure_database():
    """Create and fill the company database if it is missing or empty. Returns True if it was seeded now."""
    if _count_rows("customers"):
        log(f"Veritabanı hazır: {config.DB_PATH}")
        return False
    from db import seed

    log("Şirket veritabanı oluşturuluyor...")
    seed.main()
    return True


def ensure_demo_users():
    """Create the demo accounts when there are no users yet. Returns the usernames created now."""
    if os.environ.get("CREATE_DEMO_USERS", "1") != "1":
        log("Demo hesapları atlandı (CREATE_DEMO_USERS=0).")
        return []
    if _count_rows("users"):
        log("Kullanıcılar zaten var, demo hesapları oluşturulmadı.")
        return []
    from auth.users import create_demo_users

    created = create_demo_users()
    log(f"Demo hesapları oluşturuldu: {', '.join(created)} (şifreler README'deki Docker bölümünde)")
    return created


def warn_if_not_encrypting():
    """Say clearly when personal fields will be stored without encryption. Returns True if a warning was printed."""
    if os.environ.get("FERNET_KEY"):
        return False
    log("UYARI: FERNET_KEY tanımlı değil. Yeni oluşturulan veritabanında müşteri telefon ve")
    log("       TC numaraları ŞİFRELENMEDEN saklanır. Şifreleme için .env dosyası oluşturun (.env.example).")
    return True


def main():
    log(f"Ollama bekleniyor: {config.OLLAMA_URL}")
    if wait_for_ollama():
        ensure_model()
    else:
        log("Ollama'ya ulaşılamadı. Uygulama açılacak ama LLM cevapları çalışmayacak.")

    ensure_index()
    warn_if_not_encrypting()
    ensure_database()
    ensure_demo_users()

    app_path = str(config.BASE_DIR / "app.py")
    log(f"Uygulama başlatılıyor: http://localhost:{config.FLASK_PORT}")
    # Replace this process with our own app.py (same Python, no shell involved)
    os.execv(sys.executable, [sys.executable, app_path])  # nosec B606


if __name__ == "__main__":
    main()
