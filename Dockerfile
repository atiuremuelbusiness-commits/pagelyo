FROM python:3.13-slim

# LibreOffice (Word -> PDF), Tesseract + language packs (OCR), fonts close to Microsoft metrics for faithful layout
RUN apt-get update && apt-get install -y --no-install-recommends \
      libreoffice-writer-nogui \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra tesseract-ocr-spa tesseract-ocr-deu \
      tesseract-ocr-ita tesseract-ocr-por \
      fonts-dejavu fonts-liberation fonts-crosextra-carlito fonts-crosextra-caladea \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .

RUN useradd --create-home --uid 10001 pagelyo && mkdir -p /data && chown pagelyo /data
USER pagelyo
ENV APP_ENV=production DATA_DIR=/data HOME=/home/pagelyo PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"

# ONE process on purpose: the job queue and upload registry live in memory (see docs/ARCHITECTURE.md).
# Scale with WORKERS (conversion threads), not with uvicorn --workers.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
