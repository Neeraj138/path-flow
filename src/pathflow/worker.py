import hashlib
from time import perf_counter
from uuid import UUID

import numpy as np
import openslide
from celery import Celery
from celery.signals import worker_process_init, worker_ready
from sqlalchemy import text

from .config import REDIS_URL, slide_file
from .db.models import Job, Session, Status, engine, transition
from .inference import BACKENDS, AttentionMILHead
from .qc import check_slide, with_coverage
from .telemetry import configure_logs, event
from .tiler import select_regions

app = Celery("pathflow", broker=REDIS_URL)
app.conf.update(task_acks_late=True, worker_prefetch_multiplier=1, task_ignore_result=True,
                task_reject_on_worker_lost=True, broker_transport_options={"visibility_timeout": 21600})

_cpu_models = {}


def load_backend(name):
    if name == "modal_gpu":
        return BACKENDS[name](), False
    cached = name in _cpu_models
    if not cached:
        _cpu_models[name] = BACKENDS[name]()
    return _cpu_models[name], cached


def process(db, job):
    start = perf_counter()
    times = {}

    def record(status, message, **metadata):
        job.timings = {**times, "total_s": perf_counter() - start}
        transition(db, job, status, message, **metadata)

    if job.status != Status.QUEUED:
        job.attempt += 1
    record(Status.QC, "Checking slide readability, coverage and focus")
    path = slide_file(job.slide_path)
    t = perf_counter()
    with path.open("rb") as f:
        job.slide_sha256 = hashlib.file_digest(f, "sha256").hexdigest()
    times["hash_s"] = perf_counter() - t
    t = perf_counter()
    qc, _ = check_slide(path)
    job.qc_result = qc
    times["qc_s"] = perf_counter() - t
    if qc["status"] == "QC_REJECTED":
        job.error_message = qc.get("error") or qc["reason"]
        record(Status.QC_REJECTED, f"QC rejected slide: {job.error_message}")
        return

    record(Status.TILING, "Selecting 224x224 tissue tiles at 20x")
    t = perf_counter()
    with openslide.OpenSlide(str(path)) as slide:
        tiles, coverage = select_regions(slide, job.max_tiles)
    times["tiling_s"] = perf_counter() - t
    job.tile_count = len(tiles)
    job.qc_result = with_coverage(qc, coverage)
    job.tiles_payload = {**coverage, "tiles": []}
    if not tiles:
        record(Status.QC_REJECTED, "No eligible tissue tiles")
        return

    record(Status.INFERRING, f"Embedding {len(tiles)} tiles with {job.backend}", **coverage)
    t = perf_counter()
    backend, cached = load_backend(job.backend)
    times["model_load_s"] = perf_counter() - t
    t = perf_counter()
    # Keep decoded RGB memory bounded, even for uncapped slides.
    features = np.empty((len(tiles), 1024), dtype=np.float32)
    with openslide.OpenSlide(str(path)) as slide:
        for offset in range(0, len(tiles), 64):
            batch = tiles[offset:offset + 64]
            features[offset:offset + len(batch)] = backend.embed([r.read(slide) for r in batch])
            if job.backend == "modal_gpu":
                times.setdefault("modal_calls", []).extend(backend.metrics)
    times["embedding_s"] = perf_counter() - t
    record(Status.AGGREGATING, "Pooling tile embeddings with demo Attention-MIL",
           model_cache_hit=cached, model_load_s=times["model_load_s"])
    t = perf_counter()
    job.risk_score, weights = AttentionMILHead()(features)
    job.tiles_payload = {**coverage, "tiles": [
        tile.record(weight) for tile, weight in zip(tiles, weights, strict=True)
    ]}
    times["aggregation_s"] = perf_counter() - t
    record(Status.COMPLETED, "Demo results saved", tile_count=len(tiles))


@worker_process_init.connect
def init_child(**kwargs):
    configure_logs()
    engine.dispose(close=False)
    event("worker_process_ready")


def lock_key(job_id):
    return UUID(str(job_id)).int % (2**63)


@worker_ready.connect
def recover_interrupted(**kwargs):
    """Whole-container SIGKILL leaves no Celery parent to reject lost tasks."""
    configure_logs()
    with engine.connect() as conn:
        if conn.scalar(text("SELECT to_regclass('jobs')")) is None:
            return  # First boot may race API schema initialization.
        ids = conn.scalars(text("""
            SELECT id FROM jobs WHERE status IN ('QC','TILING','INFERRING','AGGREGATING')
        """)).all()
    for job_id in ids:
        # Release the probe before publishing. The task rechecks lock and status.
        with engine.begin() as conn:
            idle = conn.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"),
                               {"key": lock_key(job_id)})
        if idle:
            process_slide.delay(str(job_id))
            event("recovery_requested", job_id)


@app.task(name="pathflow.process_slide")
def process_slide(job_id):
    # Keep the transaction lock on a separate connection while stage commits become visible.
    key = lock_key(job_id)
    with engine.begin() as lock, Session() as db:
        if not lock.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": key}):
            return
        job = db.get(Job, UUID(job_id))
        if not job or job.status in (Status.COMPLETED, Status.FAILED, Status.QC_REJECTED):
            return
        try:
            process(db, job)
        except Exception as exc:
            event("processing_error", job_id, error=type(exc).__name__)
            db.rollback()
            db.refresh(job)
            job.error_message = f"{type(exc).__name__}: {exc}"[:1000]
            transition(db, job, Status.FAILED, job.error_message)
