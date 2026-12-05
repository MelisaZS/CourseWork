# docmind app image (Flask + RAG + agents). Ollama runs in its own container (docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# CPU-only PyTorch first: the default Linux wheel brings ~3 GB of CUDA libraries we do not use.
# Copying requirements.txt alone keeps this slow step cached when only the code changes.
COPY requirements.txt .
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.txt

COPY . .

# Listen on all interfaces inside the container so the published port works
ENV FLASK_HOST=0.0.0.0 \
    FLASK_PORT=5000
EXPOSE 5000

# Creates the index, database and demo users if they are missing, then runs: python app.py
CMD ["python", "startup.py"]
