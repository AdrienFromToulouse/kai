# kai chat agent for Bedrock AgentCore Runtime.
#
# Build context is the REPO ROOT so the uv workspace member packages/kai_core is
# reachable:  docker build -f apps/agent/Dockerfile .
#
# The architecture is pinned by the CDK DockerImageAsset (linux/arm64, which
# AgentCore requires) rather than here, so there is one authority for it.

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

WORKDIR /app

ENV UV_SYSTEM_PYTHON=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_NO_PROGRESS=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # Tells the AgentCore SDK to bind 0.0.0.0 instead of loopback.
    DOCKER_CONTAINER=1

# Workspace skeleton first: uv needs the root manifest, the lockfile and every
# member's pyproject to interpret the lock, but none of the source yet.
COPY pyproject.toml uv.lock ./
COPY apps/agent/pyproject.toml apps/agent/
COPY apps/backend/pyproject.toml apps/backend/
COPY packages/kai_core/pyproject.toml packages/kai_core/

# Third-party dependencies for the agent only, exactly as locked. Workspace
# members are excluded here and installed from source below.
RUN uv export --frozen --no-dev --no-emit-workspace --package agent \
    | uv pip install --system -r -

# Own layer: editing the shared library does not rebuild the dependency layer.
COPY packages/kai_core/ packages/kai_core/
RUN uv pip install --system --no-deps ./packages/kai_core

COPY apps/agent/kai_agent/ ./kai_agent/

RUN useradd --create-home --uid 1000 agent
USER agent

EXPOSE 8080

# aws-opentelemetry-distro configures itself from the environment AgentCore
# injects, but the instrumentation still has to be attached at launch.
CMD ["opentelemetry-instrument", "python", "-m", "kai_agent.main"]
