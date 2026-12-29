import os
from ..telemetry import event
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, create_engine, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


class Status(StrEnum):
    QUEUED = "QUEUED"
    QC = "QC"
    TILING = "TILING"
    INFERRING = "INFERRING"
    AGGREGATING = "AGGREGATING"
    COMPLETED = "COMPLETED"
    QC_REJECTED = "QC_REJECTED"
    FAILED = "FAILED"


class Backend(StrEnum):
    local_cpu = "local_cpu"
    onnx_cpu = "onnx_cpu"
    modal_gpu = "modal_gpu"


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    slide_filename: Mapped[str]
    slide_path: Mapped[str]
    slide_sha256: Mapped[str | None]
    patient_metadata: Mapped[dict | None] = mapped_column(JSONB)
    backend: Mapped[Backend] = mapped_column(Enum(Backend))
    max_tiles: Mapped[int | None]
    status: Mapped[Status] = mapped_column(Enum(Status))
    qc_result: Mapped[dict | None] = mapped_column(JSONB)
    risk_score: Mapped[float | None]
    tile_count: Mapped[int] = mapped_column(default=0)
    tiles_payload: Mapped[dict | None] = mapped_column(JSONB)
    timings: Mapped[dict] = mapped_column(JSONB, default=dict)
    model_version: Mapped[str] = mapped_column(default="owkin/phikon-v2+demo-mil-seed42-v1")
    attempt: Mapped[int] = mapped_column(default=1)
    error_message: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())
    job_events: Mapped[list["JobEvent"]] = relationship(order_by="JobEvent.id", lazy="raise")


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    status: Mapped[Status] = mapped_column(Enum(Status))
    attempt: Mapped[int]
    message: Mapped[str]
    details: Mapped[dict] = mapped_column("metadata", JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def transition(session, job, status, message, **details):
    """Commit the snapshot and its audit entry in a single transaction."""
    job.status = status
    session.flush()
    session.add(JobEvent(job_id=job.id, status=status, attempt=job.attempt,
                         message=message, details=details))
    session.commit()
    event("job_transition", job.id, status=status, attempt=job.attempt, backend=job.backend)


def init_db():
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(420041)"))
        Base.metadata.create_all(conn)
        conn.execute(text("ALTER TABLE jobs ALTER COLUMN max_tiles DROP NOT NULL"))
        conn.execute(text("""
            CREATE OR REPLACE FUNCTION deny_event_change() RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'job_events is append-only';
            END;
            $$ LANGUAGE plpgsql
        """))
        conn.execute(text("""
            CREATE OR REPLACE TRIGGER append_only
            BEFORE UPDATE OR DELETE OR TRUNCATE ON job_events
            FOR EACH STATEMENT EXECUTE FUNCTION deny_event_change()
        """))
