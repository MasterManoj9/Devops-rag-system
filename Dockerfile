FROM python:3.11-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home reviewer && mkdir data && chown reviewer data
COPY requirements-dashboard.txt .
RUN pip install --timeout 120 --no-cache-dir -r requirements-dashboard.txt

FROM base AS cli
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --timeout 120 --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch
RUN pip install --timeout 120 --no-cache-dir -r requirements.txt
COPY config/config.py config/architecture.json config/
COPY src/ src/
USER reviewer
ENTRYPOINT ["python", "-m", "src.main"]

FROM cli AS dashboard
ENTRYPOINT []
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn src.api.app:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
