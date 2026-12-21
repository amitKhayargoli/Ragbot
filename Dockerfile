FROM node:22-bookworm-slim AS frontend
WORKDIR /app
COPY package.json package-lock.json ./
COPY apps/dashboard/package.json apps/dashboard/package.json
COPY apps/chat-widget/package.json apps/chat-widget/package.json
COPY sdks/web/package.json sdks/web/package.json
RUN npm ci
COPY apps/dashboard apps/dashboard
COPY apps/chat-widget apps/chat-widget
COPY sounds sounds
COPY sdks/web sdks/web
COPY scripts/check-bundle-size.mjs scripts/check-bundle-size.mjs
COPY tsconfig.base.json tsconfig.base.json
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
COPY backend/pyproject.toml backend/uv.lock backend/
COPY backend/src backend/src
RUN pip install --no-cache-dir uv && uv sync --directory backend --frozen --no-dev --group migration
COPY backend/alembic.ini backend/alembic.ini
COPY backend/alembic backend/alembic
COPY backend/scripts backend/scripts
COPY scripts/ragbot-web-server.mjs scripts/ragbot-web-server.mjs
COPY --from=frontend /app/apps/dashboard/dist apps/dashboard/dist
COPY --from=frontend /app/apps/chat-widget/dist apps/chat-widget/dist
ENV PATH=/app/backend/.venv/bin:$PATH PYTHONPATH=/app/backend/src PYTHONUNBUFFERED=1
EXPOSE 8080
