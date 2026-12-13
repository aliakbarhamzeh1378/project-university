import os
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DB_PATH = os.getenv("DB_PATH", "surveillance.db")
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_conn, _connection_record):
    cursor = dbapi_conn.cursor()
    if DB_PATH != ":memory:":
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    node_id = Column(String, index=True, nullable=False)
    event_type = Column(String, index=True, nullable=False)  # INTRUSION | LOITERING
    track_id = Column(String, nullable=False)
    confidence = Column(Float, nullable=False)
    timestamp = Column(DateTime, index=True, nullable=False)
    duration_sec = Column(Float, default=0.0)
    bbox = Column(Text, default="[]")
    snapshot_path = Column(String, nullable=True)
    detected_class = Column(String, nullable=True)
    plate_text = Column(String, index=True, nullable=True)
    # Client-generated unique id for idempotent event delivery (dedup on retry)
    event_uid = Column(String, unique=True, index=True, nullable=True)


class EdgeNode(Base):
    __tablename__ = "edge_nodes"

    node_id = Column(String, primary_key=True)
    last_seen = Column(DateTime, nullable=False)
    cpu_percent = Column(Float, default=0.0)
    ram_percent = Column(Float, default=0.0)
    fps = Column(Float, default=0.0)
    model_format = Column(String, default="pt")
    bandwidth_saved_mb = Column(Float, default=0.0)
    status = Column(String, default="online")  # online | offline


class ROIConfig(Base):
    __tablename__ = "roi_config"

    id = Column(Integer, primary_key=True)
    polygon_json = Column(Text, default="[]")
    loitering_threshold_sec = Column(Float, default=10.0)
    updated_at = Column(DateTime, default=_utc_now)


def init_db():
    Base.metadata.create_all(bind=engine)
    # Lightweight schema migration for existing SQLite databases
    with engine.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(events)").fetchall()}
        if "detected_class" not in cols:
            conn.exec_driver_sql("ALTER TABLE events ADD COLUMN detected_class VARCHAR")
        if "plate_text" not in cols:
            conn.exec_driver_sql("ALTER TABLE events ADD COLUMN plate_text VARCHAR")
        if "event_uid" not in cols:
            conn.exec_driver_sql("ALTER TABLE events ADD COLUMN event_uid VARCHAR")
        conn.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_events_event_uid "
            "ON events (event_uid) WHERE event_uid IS NOT NULL"
        )
        conn.commit()
    db = SessionLocal()
    try:
        if not db.query(ROIConfig).first():
            default_roi = ROIConfig(
                polygon_json="[[0.3,0.3],[0.7,0.3],[0.7,0.7],[0.3,0.7]]",
                loitering_threshold_sec=10.0,
            )
            db.add(default_roi)
            db.commit()
    finally:
        db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
