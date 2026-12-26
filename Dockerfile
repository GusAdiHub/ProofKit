# syntax=docker/dockerfile:1.7
# ProofKit PoC remote browser (Gate 1): Xvfb + Chromium (Playwright) + x11vnc + websockify
# + noVNC + Nginx dalam satu container non-root. Hanya Nginx :8080 yang dipetakan ke host.

FROM python:3.12-slim-bookworm AS base

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

# libatomic1: driver Node.js bawaan Playwright (Node >= 25) ter-link ke libatomic dan harus
# ada sebelum `playwright install` dijalankan; daftar `--with-deps chromium` untuk Debian 12
# tidak memuatnya (lihat utils/docker/Dockerfile.noble resmi Playwright v1.66.1).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl libatomic1 nginx supervisor websockify x11vnc xvfb \
    && rm -rf /var/lib/apt/lists/*

# noVNC dipin versi + checksum.
ARG NOVNC_VERSION=1.5.0
ARG NOVNC_SHA256=6a73e41f98388a5348b7902f54b02d177cb73b7e5eb0a7a0dcf688cc2c79b42a
RUN curl -fsSL -o /tmp/novnc.tgz "https://github.com/novnc/noVNC/archive/refs/tags/v${NOVNC_VERSION}.tar.gz" \
    && echo "${NOVNC_SHA256}  /tmp/novnc.tgz" | sha256sum -c - \
    && tar -xzf /tmp/novnc.tgz -C /opt \
    && mv "/opt/noVNC-${NOVNC_VERSION}" /opt/novnc \
    && rm /tmp/novnc.tgz

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
# Chromium + dependensi sistem (font, library X11) sesuai versi Playwright di uv.lock.
RUN /app/.venv/bin/playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY src ./src
RUN uv sync --frozen --no-dev

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin proofkit \
    && mkdir -p /data /tmp/.X11-unix \
    && chmod 1777 /tmp/.X11-unix \
    && chown proofkit:proofkit /data

COPY deploy/nginx.conf deploy/supervisord.conf /etc/proofkit/

ENV DISPLAY=:99 \
    PROOFKIT_DATA_DIR=/data \
    PROOFKIT_SCREEN=1280x960x24 \
    PROOFKIT_CHROMIUM_SANDBOX=true \
    PROOFKIT_AUTOSTART_BROWSER=true

# ---- runtime ----
FROM base AS runtime
USER proofkit
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4)"]
CMD ["supervisord", "-c", "/etc/proofkit/supervisord.conf"]

# ---- test: jalankan suite pytest di Linux (docker build --target test) ----
FROM base AS test
RUN uv sync --frozen
COPY tests ./tests
COPY extension ./extension
RUN chown -R proofkit:proofkit /app
USER proofkit
ENV PROOFKIT_DATA_DIR=/tmp/proofkit-test PROOFKIT_AUTOSTART_BROWSER=false
CMD ["/app/.venv/bin/pytest", "-q"]
