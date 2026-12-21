# Built by Render (not locally). Single service: API + web UI.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

WORKDIR /srv
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY app ./app
COPY prompts ./prompts
COPY data ./data
COPY static ./static

RUN useradd -m appuser && chown -R appuser /srv
USER appuser

EXPOSE 8000
# Render injects $PORT; default 8000 (the AutoRocket Hostinger compose maps 8000). One worker: the DB pool and rate limiter are in-process.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
