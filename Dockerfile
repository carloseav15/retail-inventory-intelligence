FROM node:24-bookworm-slim AS frontend
WORKDIR /site
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package*.json ./
RUN npm ci --ignore-scripts
COPY web/ .
RUN npm run check && npm run build && npm prune --omit=dev --ignore-scripts
USER node
CMD ["./node_modules/.bin/next","start","-H","0.0.0.0","-p","3000"]

FROM ghcr.io/astral-sh/uv:0.12.20 AS uv
FROM python:3.12-slim-bookworm AS backend
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /service
ENV PATH="/service/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --extra aws --locked --no-dev --no-install-package pgserver --no-cache
COPY app app
COPY sql sql
COPY examples examples
COPY cloud_report.py inventory.py rfid_demo.py container_seed.py ./
USER 10001:10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-proxy-headers"]
