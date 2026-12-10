# SANAD Dual RAG API
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Application code and the small corpus manifests the API reads at startup
# (law number/year for citations). Corpus text lives in PostgreSQL.
COPY app ./app
COPY data/processed/*_manifest.json ./data/processed/

RUN useradd --create-home --uid 10001 sanad \
    && mkdir -p /app/data/cache && chown -R sanad:sanad /app/data
USER sanad

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/v1/health', timeout=4).status==200 else 1)"

CMD ["python", "-m", "uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
