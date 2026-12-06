FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QG_HOST=0.0.0.0 \
    QG_PORT=8792 \
    QG_CONFIG=/app/qg.config.json \
    QG_DATA_DIR=/opt/data/qg

WORKDIR /app
COPY . /app

EXPOSE 8792
CMD ["python", "server.py"]
