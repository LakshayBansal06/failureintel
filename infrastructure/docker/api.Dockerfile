FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md ./
COPY apps ./apps
COPY services ./services
COPY ml ./ml
COPY evaluation ./evaluation
COPY scripts ./scripts
COPY config ./config
COPY infrastructure/migrations ./infrastructure/migrations
COPY alembic.ini ./
RUN pip install --no-cache-dir -e ".[models,ocr,mlops,full]"
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
