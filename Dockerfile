# Campaign Forge: the campaign app and the HTTP API. See docs/DEPLOYMENT.md.
#   docker build -t campaign-forge .

# 1. Build the campaign app. Nothing of Node.js gets into the image.
FROM node:24-slim AS web
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
COPY app/static/fonts /build/app/static/fonts
# It writes to /build/src/campaign_forge/web_dist.
RUN npm run build

# 2. Install the package with the app in it.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY --from=web /build/src/campaign_forge/web_dist ./src/campaign_forge/web_dist
RUN pip install ".[api,google]"

# Run as an unprivileged user; everything that is stored lives on the /data volume.
RUN useradd --create-home --uid 10001 forge \
    && mkdir -p /data \
    && chown forge:forge /data
USER forge

ENV CF_RUN_STORE=sqlite \
    CF_MEMORY_DB=/data/campaign_forge.db \
    CF_RUNS_DIR=/data/runs \
    CF_OUTPUT_DIR=/data/briefs

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

CMD ["python", "-m", "campaign_forge.api", "--host", "0.0.0.0"]
