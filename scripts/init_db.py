"""
Initialize the MySQL database from tables.sql.
Run when bootstrapping a fresh MySQL instance.

Usage:
    python scripts/init_db.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

from src.db.database import Base, engine
from src.db import models  # noqa: F401  (registers all models)


def main() -> None:
    print(f"Connecting to: {os.getenv('DATABASE_URL', 'not set')}")
    print("Creating tables…")
    Base.metadata.create_all(bind=engine)
    print("Done.")


if __name__ == "__main__":
    main()
