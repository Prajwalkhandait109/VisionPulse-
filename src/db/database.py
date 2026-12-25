from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import os
from loguru import logger
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is not set. Check your .env file.")

_host_part = DATABASE_URL.split("@")[-1] if "@" in DATABASE_URL else "local"
logger.info(f"Connecting to database: {_host_part}")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

from src.db.models import Base  # noqa: E402


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
