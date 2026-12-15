# CAD Studio API + web app image (F31).
#
#   docker build -t cadstudio-api .
#
# FreeCAD comes from the Debian package and runs as its own process (CLAUDE.md rule 8); it is never imported into the
# Python environment. The package version is whatever Debian ships on the base image: the build prints it, and the
# container's /api/v1/diagnostics/environment (doctor) reports it. It is not pinned (decision of 2026-12-16).
# No secret is baked in: every secret arrives through the environment at run time.

# ---- stage 1: build the web app ------------------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/index.html apps/web/tsconfig.json apps/web/vite.config.ts ./
COPY apps/web/src ./src
RUN npm run build

# ---- stage 2: runtime ----------------------------------------------------------------------------------------
FROM python:3.14-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends freecad \
 && rm -rf /var/lib/apt/lists/* \
 && (dpkg-query -W -f='FreeCAD package version: ${Version}\n' freecad | tee /etc/freecad-package-version)

# The server needs no Qt: the desktop shell packages (PySide6, shiboken6) are left out of the image.
WORKDIR /app
COPY requirements.txt ./
RUN grep -v -i -E '^(pyside6|shiboken6)' requirements.txt > /tmp/requirements-server.txt \
 && python -m pip install -r /tmp/requirements-server.txt \
 && rm /tmp/requirements-server.txt

COPY . /app
COPY --from=web /web/dist /app/web

RUN useradd --system --uid 10001 --create-home --home-dir /data cadstudio \
 && mkdir -p /data/workspace /app/output && chown -R cadstudio:cadstudio /data /app/output
# ^ /app/output: the older single-user routes write to <code>/output (F00 issue, path hardcoded). Not on the volume.
USER cadstudio

ENV HOME=/data \
    FREECAD_CMD=/usr/bin/freecadcmd \
    CADSTUDIO_ENVIRONMENT=production \
    CADSTUDIO_API_WORKSPACE=/data/workspace \
    CADSTUDIO_DATABASE_URL=sqlite:////data/cadstudio.sqlite3 \
    CADSTUDIO_WEB_DIST=/app/web \
    CADSTUDIO_VERSION_FILE=/app/VERSION
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=8).status == 200 else 1)"]
CMD ["python", "scripts/container_start.py"]
