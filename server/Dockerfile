FROM python:3.12-slim
WORKDIR /app
COPY requirements-runtime.txt .
RUN pip install --no-cache-dir -r requirements-runtime.txt && mkdir /data && chown 10001 /data
COPY --chmod=644 main.py projects.py .
USER 10001
ENV RELAY_DB=/data/relay.db
CMD ["uvicorn","main:factory","--factory","--host","0.0.0.0","--port","8765","--no-access-log"]
