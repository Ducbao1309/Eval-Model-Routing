FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY apps/api/requirements.txt /app/apps/api/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/apps/api/requirements.txt

COPY apps/api /app/apps/api
COPY apps/worker /app/apps/worker

ENV PYTHONPATH=/app/apps/worker:/app/apps/api

WORKDIR /app/apps/worker

CMD ["arq", "worker_app.main.WorkerSettings"]
