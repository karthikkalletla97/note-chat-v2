# Stage 1 installs the packages and downloads the search models, so the app starts without internet.
FROM python:3.13-slim AS build
RUN pip install --no-cache-dir uv
WORKDIR /srv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy FASTEMBED_CACHE_PATH=/models
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app/__init__.py app/embeddings.py app/
RUN .venv/bin/python -c "from app.embeddings import _embedder, _reranker; _embedder(); _reranker()"

# Stage 2 keeps only what is needed to run, as a user without admin rights.
FROM python:3.13-slim
RUN useradd --system app
WORKDIR /srv
COPY --from=build /srv/.venv .venv
COPY --from=build --chown=app /models /models
COPY app app
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1 FASTEMBED_CACHE_PATH=/models HF_HUB_OFFLINE=1
USER app
EXPOSE 8000
# Adds the sample customers the first time. After that it finds them and does nothing.
CMD ["sh", "-c", "python -m app.seed && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
