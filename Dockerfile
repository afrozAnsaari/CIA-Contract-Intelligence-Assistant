# Contract Intelligence Assistant (Streamlit) image.
#
# Build:  docker build -t cia-app .
# Run:    docker run -p 8501:8501 cia-app          ->  http://localhost:8501
#
# The final config is BM25-only: the index is rebuilt in memory at startup from
# data/raw (committed to git), so the container needs no volume or database.
#
# Base images are pinned by digest so every build uses exactly the same OS
# and Python. To update: docker pull python:3.13-slim, then copy the new
# digest from `docker inspect --format '{{index .RepoDigests 0}}' python:3.13-slim`.

# ---- build stage: install dependencies into a virtualenv (never shipped) ----
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS builder

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# requirements.txt = runtime deps only (no torch / llama-cpp; the final config doesn't use them).
COPY requirements.txt .
RUN pip install -r requirements.txt


# ---- runtime stage: only the virtualenv and the app code ----
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    # Streamlit reads these, so the platform can override them without a new image.
    # Render sets PORT; the entrypoint maps it onto STREAMLIT_SERVER_PORT.
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    CIA_CONFIG=configs/final.yaml

WORKDIR /app

# Run as an unprivileged user, never root.
RUN useradd --create-home --uid 10001 app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app .streamlit ./.streamlit
COPY --chown=app:app configs ./configs
COPY --chown=app:app data/raw ./data/raw
COPY --chown=app:app data/unanswerable_queries.json ./data/
COPY --chown=app:app src ./src
# Evaluation numbers the page displays (built by scripts/build_showcase.py).
COPY --chown=app:app artifacts/showcase ./artifacts/showcase
COPY --chown=app:app app.py ./

USER app
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=3s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", os.environ[\"STREAMLIT_SERVER_PORT\"])}/_stcore/health', timeout=2)"

# `exec` replaces the shell, so Docker's stop signal (SIGTERM) reaches Streamlit
# directly. The shell is only there to honour Render's $PORT when it is set.
CMD ["sh", "-c", "exec streamlit run app.py --server.port \"${PORT:-$STREAMLIT_SERVER_PORT}\""]
