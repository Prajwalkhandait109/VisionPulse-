# Project Structure

```
ai_camera/
├── .dockerignore           # Files excluded from Docker build context
├── .env                    # Local secrets (NOT committed)
├── .env.example            # Template for .env
├── .gitignore              # Git ignore rules
│
├── app.py                  # Launcher — runs uvicorn with deps check + banner
├── main.py                 # FastAPI entrypoint — mounts routes & static UI
├── requirements.txt        # Python dependencies
├── tables.sql              # MySQL schema (auto-applied on Docker init)
│
├── Dockerfile              # Production container image (non-root user)
├── docker-compose.yml      # API + MySQL stack
├── README.md
│
├── src/                    # Backend application code
│   ├── db/
│   │   ├── database.py     # SQLAlchemy engine + get_db()
│   │   └── models.py       # All ORM models
│   └── routes/
│       ├── all_routes.py   # Master router — wires everything up
│       ├── Auth/           # JWT login / register / me
│       ├── Cameras/        # CRUD, config, snapshots, occupancy, zone alerts
│       ├── Ai/             # AI services, event mappings, event log
│       ├── Cloud/          # Cloud integration (MQTT/HTTPS)
│       ├── Panels/         # Gateway hardware info
│       └── System/         # Health, schedule restrictions
│
├── static/                 # Frontend assets served at /static and /
│   └── index.html          # Single-file vanilla JS UI (was gateway-ui.html)
│
├── scripts/                # Operational scripts
│   └── init_db.py          # Bootstrap fresh MySQL from models
│
├── tests/                  # Test suite
│   └── test_smoke.py       # Import + route registration smoke test
│
├── docs/                   # Documentation
│   ├── API.md              # API reference
│   └── STRUCTURE.md        # This file
│
└── legacy/                 # Old code retained for reference (NOT imported)
    ├── api.py              # Pre-refactor monolithic API
    ├── database.py         # Pre-refactor models
    ├── ai_inference.py
    ├── camera_stream.py
    ├── logic_engine.py
    ├── sandbox_server.py
    ├── old-ui/             # Older UI variant
    ├── old-deploy/         # Old HF Spaces deploy artifacts
    ├── clone/              # Sandbox/diagram clones
    └── reference/          # iam-ai-gateway reference repo
```

## Key Conventions

- **No `zoneinfo`** — IST timezone uses stdlib `timezone(timedelta(hours=5, minutes=30))` (Windows-safe)
- **All protected routes** depend on `get_current_user` (JWT bearer token)
- **MySQL JSON columns** for flexible structures: `camera_config.zones`, `schedule_configs.days`
- **Auto-create tables** on app startup via `Base.metadata.create_all`
- **Auto-seed admin user** from `ADMIN_USERNAME` / `ADMIN_PASSWORD` env vars

## Running

```powershell
# 1. Create .env from .env.example, fill MySQL credentials
copy .env.example .env

# 2. Local dev
python app.py

# 3. Docker (full stack with MySQL)
docker compose up -d
```
