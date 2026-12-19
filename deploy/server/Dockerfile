FROM node:24-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/public/ ./public/
COPY frontend/src/ ./src/
# Build only the account workspace. The separate visitor renderer is desktop-only.
RUN ./node_modules/.bin/tsc && ./node_modules/.bin/vite build \
    && test -s dist/index.html && test ! -e dist/guest.html

FROM ghcr.io/astral-sh/uv:0.13.16 AS uv
FROM python:3.12-slim-bookworm AS dependencies
WORKDIR /opt/agentdemo/backend
COPY --from=uv /uv /usr/local/bin/uv
COPY backend/pyproject.toml backend/uv.lock ./
RUN UV_PYTHON_DOWNLOADS=never uv sync --locked --no-dev --no-install-project --no-build

FROM python:3.12-slim-bookworm
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/agentdemo/backend
ENV PATH="/opt/agentdemo/backend/.venv/bin:$PATH" \
    HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencies /opt/agentdemo/backend/.venv ./.venv
COPY backend/app/ ./app/
COPY backend/migrations/ ./migrations/
COPY backend/alembic.ini ./
COPY plugins/web_search/ /opt/agentdemo/plugins/web_search/
COPY --from=frontend /build/frontend/dist/ /opt/agentdemo/frontend/dist/
USER 10001:10001
EXPOSE 8787
CMD ["python", "-m", "app.server", "serve", "--container"]
