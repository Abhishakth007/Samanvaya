# Image indexes verified with docker buildx imagetools inspect on 2026-12-12.
FROM node:24.19.0-bookworm-slim@sha256:a9f5f7c91a432850b2a8a7797adf5eadb6c733ceed61167806cee7ea7fbc29df AS web-build
WORKDIR /app/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
RUN npm test && npm run build

FROM ghcr.io/astral-sh/uv:0.11.21@sha256:ff07b86af50d4d9391d9daf4ff89ce427bc544f9aae87057e69a1cc0aa369946 AS uv
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS api-build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1
WORKDIR /app/api
COPY apps/api/ ./
# Both tests are dependencies of the final image, including with BuildKit.
COPY --from=web-build /app/web/dist /app/web
ENV WEB_DIST_DIR=/app/web
RUN uv sync --locked --python /usr/local/bin/python --group dev --no-editable \
    && uv run --no-sync pytest \
    && uv sync --locked --python /usr/local/bin/python --no-dev --no-editable

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime
ENV PATH="/app/api/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    WEB_DIST_DIR=/app/web PORT=8080
WORKDIR /app
COPY --from=api-build /app/api/.venv /app/api/.venv
COPY --from=api-build /app/web /app/web
USER 10001:10001
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn samanvaya.main:app --host 0.0.0.0 --port \"${PORT:-8080}\""]
