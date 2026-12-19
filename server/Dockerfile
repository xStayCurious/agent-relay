FROM python:3.12-slim
WORKDIR /app
COPY requirements-runtime.txt .
RUN pip install --no-cache-dir -r requirements-runtime.txt && mkdir /data && chown 10001 /data
COPY main.py projects.py dispatch.py dispatch_contract.py codex_cli.py claude_local.py manager.py github_evidence.py owner_actions.py role_ipc.py github_dispatch.py runtime.py simulation.py direct.py repo_check.py autopilot.py /app/
RUN chmod 0644 /app/*.py
USER 10001:10001
ENV RELAY_DB=/data/relay.db
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/live', timeout=2).close()"]
CMD ["uvicorn","main:factory","--factory","--host","0.0.0.0","--port","8765","--no-access-log"]
