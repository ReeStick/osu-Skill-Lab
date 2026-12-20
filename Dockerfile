FROM mcr.microsoft.com/dotnet/sdk:8.0-bookworm-slim AS geometry-builder
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
WORKDIR /reference
COPY tests/reference/OsuReference.csproj tests/reference/packages.lock.json ./
RUN dotnet restore --locked-mode
COPY tests/reference/Program.cs ./
RUN dotnet publish --no-restore -c Release -o /output
# Portable NuGet publish contains native binaries for all OSes. Keep the
# native assets reachable by the Debian Linux target's RID fallback.
ARG TARGETARCH
RUN case "$TARGETARCH" in amd64) rid=x64 ;; arm64) rid=arm64 ;; *) exit 1 ;; esac \
    && find /output/runtimes -mindepth 1 -maxdepth 1 -type d \
       ! -name "linux-$rid" ! -name linux ! -name unix -exec rm -rf {} +

FROM python:3.12-slim-bookworm AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:/usr/share/dotnet:$PATH" \
    DOTNET_ROOT=/usr/share/dotnet DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    OSU_LAB_SEGMENT_REFERENCE_DLL=/app/reference/OsuReference.dll
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libicu72 libgssapi-krb5-2 libssl3 libstdc++6 zlib1g && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app
RUN mkdir -p /var/lib/osu-skill-lab/models && chown app:app /var/lib/osu-skill-lab/models
COPY --from=builder /app/.venv /app/.venv
COPY --from=mcr.microsoft.com/dotnet/runtime:8.0-bookworm-slim /usr/share/dotnet /usr/share/dotnet
COPY --from=geometry-builder /output /app/reference
COPY alembic.ini ./
COPY migrations ./migrations
USER app
EXPOSE 8000
CMD ["uvicorn", "osu_skill_lab.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
