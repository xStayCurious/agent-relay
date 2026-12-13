# Development
Follow AGENTS.md. From the checkout root on Python 3.12 run
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r server/requirements-dev.txt
.venv/bin/python -m pytest server
```
For local testing export a fresh RELAY_KEY using `export RELAY_KEY=$(openssl rand -hex 32)` then run `.venv/bin/uvicorn main:factory --factory --app-dir server --host 127.0.0.1 --port 8765 --no-access-log`. Use CONTRACTS.md for requests.

GitHub Actions builds Android from source with JDK 17, SDK 35 and Gradle 8.9 via `gradle -p android :app:assembleDebug`. Do not commit builds or signing material.

Merge only after dependencies merge, scoped review, green server and APK jobs, applicable TEST_MATRIX.md evidence, security and secret review, updated contracts for interface changes and owner approval. Document remaining manual checks. No direct main pushes.
