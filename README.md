# AI Gateway

FastAPI + MySQL backend for AI camera analytics. Serves a single-page vanilla-JS dashboard for managing cameras, drawing detection lines/zones, occupancy counting, restricted-zone intrusion alerts, and schedule-based activity alerts.

---

## Features

- **JWT auth** — admin user auto-seeded from `.env`
- **Camera CRUD** + RTSP snapshot capture (ffmpeg)
- **Visual config** — draw counting lines and detection zones on camera snapshots
- **Restricted zones** — flag a zone as `🚫 Restricted` to alert when someone enters
- **Occupancy counting** — IN/OUT crossings with breach alerts
- **Schedule restrictions** — alert on activity during defined time windows (e.g. 21:00 → 07:00)
- **AI services** + event mapping
- **Local ONNX inference** from models in `MODELS_DIR`
- **System health** — CPU/RAM/disk/temp via psutil
- **Cloud integration** config (MQTT/HTTPS push)

---

## Quick start

```powershell
# 1. Copy env template & fill in MySQL credentials
copy .env.example .env

# 2. Install deps
pip install -r requirements.txt

# 3. Start MySQL (docker, locally, or remote) and create the database
#    The app auto-creates all tables on startup.

# 4. Run
python app.py
```

Open http://localhost:8000 — log in with `ADMIN_USERNAME` / `ADMIN_PASSWORD` from `.env`.

### Docker (full stack)

```powershell
docker compose up -d
```

This launches the API + MySQL with `tables.sql` auto-applied.

---

## Project structure

See [docs/STRUCTURE.md](docs/STRUCTURE.md).

```
src/        ← backend code (FastAPI + SQLAlchemy)
static/     ← single-file UI (index.html)
scripts/    ← bootstrap utilities
tests/      ← smoke tests
docs/       ← API.md, STRUCTURE.md
legacy/     ← archived pre-refactor code (not imported)
```

---

## API

See [docs/API.md](docs/API.md) for the full reference, or browse the live OpenAPI docs at:

- Swagger UI: http://localhost:8000/docs
- ReDoc:      http://localhost:8000/redoc

---

## Environment

| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | `mysql+pymysql://user:pass@host:3306/dbname` |
| `JWT_SECRET_KEY` | **Change in production** — at least 32 random chars |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Default `60` |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Auto-created on first startup |
| `MODELS_DIR` / `AI_MODEL_PATH` | Local ONNX model discovery/path |
| `AI_MODEL_INPUT_SIZE` | Model input size, e.g. `256` for `yolov8n_256.onnx` |

---

## Development

```powershell
# Run smoke tests
python -m pytest tests/

# Initialize a fresh database
python scripts/init_db.py
```

---

## License

Internal — © Prajwal
