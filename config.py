"""Project-wide settings. Every module reads paths and model names from here."""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# Read SECRET_KEY, FERNET_KEY ... from a local .env file (see .env.example).
# Values already set in the environment (Docker, CI) are never overwritten.
load_dotenv(BASE_DIR / ".env", override=False)

# Data locations
PDF_DIR = BASE_DIR / "data" / "pdfs"
UPLOAD_DIR = BASE_DIR / "uploads"
INDEX_PATH = BASE_DIR / "data" / "index.json"
DB_PATH = BASE_DIR / "data" / "company.db"
SUMMARIES_PATH = BASE_DIR / "data" / "summaries.json"

# Embedding model (multilingual, works with Turkish and English PDFs)
EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"

# Chunking (in words)
CHUNK_SIZE = 200
CHUNK_OVERLAP = 40

# Retrieval
TOP_K = 3

# Local LLM (Ollama). Both can be overridden with environment variables:
# Docker sets OLLAMA_URL=http://ollama:11434 (the Ollama service name in docker-compose.yml).
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

# Web search (DuckDuckGo)
WEB_MAX_RESULTS = 3
WEB_REGION = "tr-tr"

# Flask session signing key. Set SECRET_KEY in the environment (.env) to keep users
# logged in across restarts; otherwise a random key is generated at every start.
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

# Largest upload request (all selected PDFs together); a bigger one is rejected with an error message
MAX_UPLOAD_MB = 50

# bcrypt cost factor for password hashes (tests lower it to run fast)
BCRYPT_ROUNDS = 12

# Flask server address. Locally only this computer can connect (127.0.0.1);
# Docker sets FLASK_HOST so the app is reachable from outside its container.
FLASK_HOST = os.environ.get("FLASK_HOST", "127.0.0.1")
FLASK_PORT = int(os.environ.get("FLASK_PORT", "5000"))
