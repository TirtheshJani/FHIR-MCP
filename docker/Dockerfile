FROM python:3.12-slim

# curl is used by the container healthcheck; no compiler toolchain is needed
# because all runtime dependencies ship wheels for amd64 and arm64.
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

# The image serves the larger 100-patient bundle. The package also carries an
# 8-patient bundle, used when no --bundle is given.
COPY examples/synthea_patients.json.gz /data/synthea.json.gz

RUN useradd --create-home --uid 10001 appuser && chown -R appuser /data
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/health || exit 1

# 0.0.0.0 is required for the port to be reachable from outside the container.
# The server has no authentication: keep it behind the reverse proxy.
CMD ["fhir-r4b-mcp", \
     "--transport", "sse", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--bundle", "/data/synthea.json.gz"]
