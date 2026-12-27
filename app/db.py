import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

ROOT = Path(__file__).resolve().parent.parent
URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'dapter.db'}")
UP = Path(os.getenv("UPLOAD_DIR", ROOT / "uploads"))

lite = URL.startswith("sqlite")
engine = create_engine(
    URL, connect_args={"check_same_thread": False} if lite else {}
)

if lite:
    @event.listens_for(engine, "connect")
    def _enable_fk(c, _):
        c.execute("PRAGMA foreign_keys=ON")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
