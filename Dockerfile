FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingest/ /app/ingest/
COPY db/ /app/db/
COPY config/ /app/config/
ENV PYTHONPATH=/app/ingest NIT_ROOT=/app
WORKDIR /app/ingest
