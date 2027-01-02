FROM node:26.15.1-bookworm-slim@sha256:91800df00693b328158b9ed5ed77eb28d63afdba500fed37789eed57dc17e214 AS frontend
WORKDIR /src
# npm, not corepack: corepack may not know the keys that sign newer pnpm releases.
COPY frontend/package.json frontend/pnpm-lock.yaml ./
# The packageManager field names the exact version.
# hadolint ignore=DL3016
RUN npm install -g "$(node -p 'require("./package.json").packageManager')"
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

# yt-dlp needs a JS runtime since 2025.11.12, Deno 2.3.0 or later.
FROM denoland/deno:bin-2.9.5@sha256:0d1262facd139e815217c001945eb822c7a78584cf660142c34a6b53effec1aa AS deno

FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

# The venv's python links to /usr/local/bin/python3, so this stage and the
# final stage use the same base image and the same /app path.
FROM python:3.14.11-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS backend
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY backend/savetube ./savetube
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

# Debian slim, not distroless: ffmpeg pulls a large tree of shared libraries.
# glibc, because Deno does not support musl.
FROM python:3.14.11-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
COPY --from=deno /deno /usr/local/bin/deno
# Debian's ffmpeg pulls Mesa and LLVM (about 180 MB) through libavdevice. The
# static builds checked lack codecs Debian has, or are a newer major version.
# No version pin: Debian drops a superseded version from its archive, which would break the build.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
# The venv needs no pip, and the scan reports the packages pip bundles.
RUN python -m pip uninstall -y --root-user-action=ignore pip

WORKDIR /app
# --no-editable installs savetube into the venv, so the venv is the whole backend.
COPY --from=backend /app/.venv ./.venv
COPY --from=frontend /src/dist ./static

# HOME and DENO_DIR point at /tmp, the one writable path under readOnlyRootFilesystem.
ENV PATH=/app/.venv/bin:$PATH \
    SAVETUBE_STATIC_DIR=/app/static \
    HOME=/tmp \
    DENO_DIR=/tmp/deno
USER 1000:1000
EXPOSE 8000 9090
ENTRYPOINT ["savetube"]
CMD ["web"]
