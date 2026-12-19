FROM node:22-bookworm-slim AS node
RUN npm install --global typescript@5.8.3 @biomejs/biome@1.9.4
FROM python:3.11-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/typescript/bin/tsc /usr/local/bin/tsc && ln -s /usr/local/lib/node_modules/@biomejs/biome/bin/biome /usr/local/bin/biome
RUN pip install --timeout 120 --retries 5 --no-cache-dir pytest pytest-cov ruff mypy bandit radon fastapi httpx requests flask pyyaml
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/work MYPY_CACHE_DIR=/tmp/mypy RUFF_CACHE_DIR=/tmp/ruff COVERAGE_FILE=/tmp/.coverage
WORKDIR /work
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN pip install --timeout 120 --no-cache-dir numpy==1.26.4 faiss-cpu==1.8.0 GitPython==3.2.1 rank-bm25 python-dotenv httpx2 tree-sitter tree-sitter-python tree-sitter-javascript tree-sitter-typescript
USER 65534:65534
