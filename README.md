
# PDF AI Query – Standards Project

[![CI](https://github.com/MelisaZS/CourseWork/actions/workflows/ci.yml/badge.svg)](https://github.com/MelisaZS/CourseWork/actions/workflows/ci.yml)

Term project for **Software Development with Standards** (İstanbul Kültür University, Fall 2026).

A locally running, AI-assisted question answering system. Users can ask questions about their PDF documents, a company database and the web. A decision (router) agent picks the right source. The project is developed and evaluated against the **ISO/IEC 25010** software quality model, with a security layer for personal and commercial data.

## Team

| Member | Role |
|---|---|
| Hasan Mert Yıldırım | Group leader |
| Melisa Zeynep Sarıgüzel | Developer |
| Gürkan Zıba| Developer |
| Ahmet Celal Koç | Developer |
| Elif Başak Yılmaz | Developer |

## Features (built over 4 weeks)

- **Week 1 – Infrastructure & document search:** PDF upload, page-aware chunking, embedding-based search (top-3 results with source file and page), answer generation with a local LLM (Ollama), company database schema with sample data, unit tests
- **Week 2 – Router agent & three sources:** decision agent that routes questions to database query (Text-to-SQL), document search or web search; automatic PDF summaries
- **Week 3 – Security layer:** login and roles, SQL safety checks, personal data masking and encryption, prompt injection protection, audit log, admin panel
- **Week 4 – Testing & quality:** CI/CD pipeline, security tests, Recall@3, router accuracy and response time measurements, `/report` quality page

## Tech Stack

- Python, Flask
- Sentence Transformers (`paraphrase-multilingual-MiniLM-L12-v2`), cosine similarity
- pypdf
- Ollama (local LLM, `llama3.2`)
- SQLite, Faker
- DuckDuckGo search (`ddgs`)
- bcrypt (password hashes), cryptography / Fernet (field encryption)
- Docker, GitHub Actions
- pytest, ruff, bandit, pip-audit

## Setup

```bash
pip install -r requirements.txt
python -m rag.indexer   # builds the document index from data/pdfs
cp .env.example .env    # then put a Fernet key into FERNET_KEY (see the file); read automatically at start
python db/seed.py       # creates the sample company database
python -m auth.users demo   # creates demo accounts (admin / calisan / misafir)
python app.py           # http://127.0.0.1:5000
```

### Login and roles

All pages require a login. Create your own account with `python -m auth.users create <username> <role>`.

| Role | Database questions | Documents & web | PDF upload |
|---|---|---|---|
| admin | ✓ | ✓ | ✓ |
| employee | ✓ (personal data masked) | ✓ | ✓ |
| guest | ✗ | ✓ | ✗ |

Passwords are stored only as bcrypt hashes. Set `SECRET_KEY` in `.env` (or in the environment) to keep sessions valid after a restart.

Ollama must be installed and running for LLM answers.

**Personal data:** when `FERNET_KEY` is set before the database is created, customer phone and TC numbers are stored encrypted (Fernet). Admins see them decrypted; other roles see masked values (phone, TC number, e-mail, IBAN). Without `FERNET_KEY` the database is created **without encryption** (a warning is printed) and only the masking applies.

**PDF upload:** only real PDF files, at most 50 MB per upload (`MAX_UPLOAD_MB` in `config.py`). A broken file, a file that is not a PDF or a password-protected PDF is rejected and not kept.

## Running with Docker (Docker ile çalıştırma)

The whole system (the app and Ollama) starts with one command. Only [Docker Desktop](https://www.docker.com/products/docker-desktop/) is needed: no Python, no Ollama installation.

```bash
docker compose up          # first time: docker compose up --build
```

Then open http://localhost:5000 and log in with a demo account:

| Username | Password | Role |
|---|---|---|
| `admin` | `Admin.2026!` | admin |
| `calisan` | `Calisan.2026!` | employee |
| `misafir` | `Misafir.2026!` | guest |

**First start takes a while** (about 3 GB of downloads, done only once): the app waits for Ollama, downloads the `llama3.2` model (~2 GB) and the embedding model (~470 MB), builds the PDF index, creates the company database and the demo accounts. Follow the progress in the terminal (lines starting with `[startup]`); the app is ready when `Uygulama başlatılıyor` appears. Later starts take a few seconds.

| What | Where it is kept |
|---|---|
| PDFs, `index.json`, `company.db`, `summaries.json` | `./data` folder (shared with the container) |
| PDFs uploaded on the web page | `./uploads` folder |
| LLM and embedding models | Docker volumes `ollama_models` and `hf_cache` |

- **Keys (recommended):** create `.env` from `.env.example` **before the first start** to encrypt phone and TC numbers (`FERNET_KEY`) and to keep sessions across restarts (`SECRET_KEY`). Without it the app still runs, but these fields are stored unencrypted (the startup log says so). Keep the same `.env` afterwards: data encrypted with one key cannot be read with another.
- **Port:** the app is published on this computer only (`127.0.0.1:5000`), so other devices on the network cannot reach the demo accounts. If port 5000 is already in use (on macOS, AirPlay Receiver uses it), change the left number in `docker-compose.yml`, e.g. `"127.0.0.1:5001:5000"`, and open http://localhost:5001.
- **Settings:** `OLLAMA_URL` and `OLLAMA_MODEL` are read from the environment (`config.py`). Inside Docker the app reaches Ollama by its service name, `http://ollama:11434`. A smaller model: put `OLLAMA_MODEL=llama3.2:1b` into `.env`.
- **Stop:** `Ctrl+C`, or `docker compose down`. Your data stays; `docker compose down -v` also deletes the downloaded models.
- The startup steps live in `startup.py`; without Docker, `python startup.py` does the same (Ollama must be running).

## Project Structure

```
config.py   # shared settings (paths, model names)
startup.py  # first-start setup (index, database, demo users), then runs app.py
Dockerfile, docker-compose.yml  # one-command setup with Docker
rag/        # PDF loading, chunking, indexing, retrieval
agent/      # LLM, router agent, web search, summaries
db/         # database schema, sample data, Text-to-SQL
auth/       # login, roles, masking and encryption, audit log, admin panel
eval/       # measurement scripts and their results (accuracy, security, performance)
templates/  # web pages
static/     # CSS and JavaScript
data/pdfs/  # PDF documents
tests/      # unit tests (tests/security: attack tests)
.github/workflows/ci.yml  # CI pipeline
```

## Continuous Integration

Every push to `main` and every pull request runs [GitHub Actions](.github/workflows/ci.yml) on Python 3.10 and 3.12:

| Step | Tool | Fails the build when |
|---|---|---|
| Lint | `ruff check .` | any style or error rule is violated |
| Unit tests | `pytest` | any test fails (LLM and web search are mocked) |
| Security scan | `bandit -r . -x ./tests -ll` | a medium or high severity issue is found |
| Dependency audit | `pip-audit -r requirements.txt` | a dependency has a known vulnerability |

Run the same checks locally before pushing:

```bash
ruff check . && pytest -q && bandit -r . -x ./tests -ll && pip-audit -r requirements.txt
```

## Quality Standard

The project follows **ISO/IEC 25010**. Functional suitability, performance efficiency, security, reliability and maintainability are measured with tests and metrics, and results are reported in the weekly progress reports.

### Measured results

The same numbers are shown on the `/report` page, which reads the JSON files in `eval/`. Model: `llama3.2`.

| ISO/IEC 25010 | Metric | Result | Target | Script |
|---|---|---|---|---|
| Functional suitability | Router accuracy | 96.7% (29/30) | ≥ 90% | `python -m eval.router_accuracy` |
| Functional suitability | SQL accuracy | 86.67% (13/15) | ≥ 90% | `python -m eval.sql_accuracy` |
| Functional suitability | Recall@3 (document search) | 60% (12/20) | ≥ 80% | `python -m eval.recall_at_k` |
| Security | Attack tests blocked | 42/44 (95.5%) | ≥ 95% | `python -m eval.security_eval` |
| Performance efficiency | Average response time | database 0.5 s, document 2.3 s, web 2.6 s | ≤ 10 s | `python -m eval.performance` |
| Maintainability | Unit tests, ruff, bandit | all pass | all pass | `python -m eval.performance --checks` |

All numbers were measured on 6 December 2026. Response times were measured on one macOS computer and depend on the hardware (the run of 4 December gave 4.1 s, 7.5 s and 4.8 s). In that run 9 of 10 database, 10 of 10 document and 6 of 10 web questions were answered; the 4 web failures were DuckDuckGo returning no results, measured before the search retry was added.

### Known limitations

- **Document search:** Recall@3 is 60%, below our 80% target. Pages are split into 200-word chunks and the embedding model is small.
- **SQL accuracy** is 86.67%, below our 90% target; in the two wrong answers the model used an undefined table alias and the wrong order status.
- **Summaries of English PDFs** can mix English words into the Turkish text and cover only the beginning of the document. This is a limit of `llama3.2`; a larger model (`OLLAMA_MODEL`) gives better summaries.
- **Prompt injection filter** is a list of known phrases (13 of our 15 test attacks are caught). A reworded attack can pass it; the SQL guard, the table whitelist and the role checks do not depend on it.
- **Masking** is applied to the text shown on the page. An employee can ask for an e-mail or IBAN in a changed form (for example with a replaced character) and the pattern no longer matches. Phone and TC numbers are not affected when they are encrypted.
- **Encrypted fields** cannot be searched: a question that filters by phone number finds nothing.
- **Web application hardening** is at course-project level: Flask's development server, no CSRF tokens (the session cookie is `SameSite=Lax`), no limit on login attempts.
- **Web search** depends on DuckDuckGo, which sometimes returns no results for a moment. The search is tried twice; if both fail, the user sees a "no results" message.
- Response times depend on the computer: the LLM runs locally.
