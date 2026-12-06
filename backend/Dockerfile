# syntax=docker/dockerfile:1
FROM node:24-alpine AS nvl-build
WORKDIR /build
COPY app/api_test/package.json app/api_test/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/api_test/neighborhood-nvl.js ./
COPY app/api_test/assets/relationships.js ./assets/
RUN npm run build

FROM python:3.12.15-slim-bookworm AS backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first so code changes don't invalidate this layer.
# INSTALL_DEV=false builds a slimmer image without pytest/httpx.
ARG INSTALL_DEV=true
COPY requirements.txt requirements-dev.txt ./
RUN pip install -r requirements.txt \
 && if [ "$INSTALL_DEV" = "true" ]; then pip install -r requirements-dev.txt; fi

COPY . .

# Non-root user; evidence files and backups live on named volumes mounted here.
RUN useradd --create-home --uid 1000 app \
 && mkdir -p /data/evidence /data/backups \
 && chown -R app:app /data
USER app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM backend AS aura
COPY --from=nvl-build /build/dist/neighborhood-nvl.js /app/app/api_test/assets/
COPY --from=nvl-build /build/node_modules/@neo4j-nvl/base/LICENSE.txt /app/app/api_test/assets/nvl-license.txt

FROM backend AS local
