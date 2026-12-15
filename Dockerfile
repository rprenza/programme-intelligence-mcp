# The HTTP server, for Cloud Run or any container host. Build it from this folder:
#
#   docker build --build-context copilot=../schedule-copilot -t programme-mcp .
#
# schedule-copilot is a sibling folder, outside the normal build context, so it is passed in by name.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY --from=copilot pyproject.toml copilot/
COPY --from=copilot src/schedule_copilot copilot/src/schedule_copilot
COPY pyproject.toml server/
COPY src/programme_mcp server/src/programme_mcp
RUN pip install ./copilot ./server && rm -rf copilot server

# The sample data is owned by root, so the server cannot change it.
COPY --from=copilot data/schedule.db data/schedule.db
COPY --from=copilot data/docs data/docs

# Cloud Run keeps files in memory only. The audit log also goes to stderr, where Cloud Logging collects it.
ENV PROGRAMME_DB=/app/data/schedule.db \
    PROGRAMME_DOCS=/app/data/docs \
    AUDIT_LOG=/tmp/audit.jsonl \
    PORT=8080

RUN useradd --uid 10001 --no-create-home app
USER 10001
EXPOSE 8080

# The server reads PORT. Tokens come from the environment at run time, never from the image.
CMD ["python", "-m", "programme_mcp.server", "--http", "--host", "0.0.0.0"]
