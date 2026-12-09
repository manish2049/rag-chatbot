FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY --chown=10001:10001 vector_store.py .
ENV HF_HOME=/opt/notewise-models \
    HF_HUB_DISABLE_XET=1 \
    TOKENIZERS_PARALLELISM=false \
    OPENBLAS_NUM_THREADS=1
RUN python -c "from vector_store import download_model; download_model()" \
    && chmod -R a+rX /opt/notewise-models
ENV HF_HUB_OFFLINE=1
COPY --chown=10001:10001 *.py ./
COPY --chown=10001:10001 public/ public/

RUN mkdir -p /app/data && chown 10001:10001 /app/data
USER 10001:10001
CMD ["sh", "-c", "exec python -m uvicorn app:app --host 0.0.0.0 --port \"${PORT:-10000}\" --workers 1"]
