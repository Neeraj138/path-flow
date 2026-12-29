from time import perf_counter
import io
import json
import os
import shutil
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from uuid import UUID, uuid4

import openslide
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from openslide.deepzoom import DeepZoomGenerator
from pydantic import TypeAdapter, ValidationError
from redis import Redis
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..config import REDIS_URL, slide_file
from ..db.models import Backend, Job, Session, Status, init_db, transition
from ..db.schemas import JobOut, Submission
from ..worker import process_slide
from ..telemetry import configure_logs, event
from . import metrics
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest


@asynccontextmanager
async def lifespan(app):
    configure_logs()
    init_db()
    yield


app = FastAPI(title="PathFlow", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


DEV_MODE = TypeAdapter(bool).validate_python(os.getenv("PATHFLOW_DEV_MODE", "false"))
DEFAULT_BACKEND = Backend(os.getenv("PATHFLOW_DEFAULT_BACKEND", "onnx_cpu"))


@app.get("/api/config")
def runtime_config(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"dev_mode": DEV_MODE, "default_backend": DEFAULT_BACKEND,
            "allow_partial_scans": DEV_MODE}


@app.middleware("http")
async def observe(request: Request, call_next):
    start = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        elapsed = perf_counter() - start
        method = request.method if request.method in {"GET", "POST", "HEAD", "OPTIONS"} else "OTHER"
        labels = (method, route, str(status))
        metrics.requests.labels(*labels).inc()
        metrics.latency.labels(*labels).observe(elapsed)
        if route not in {"/metrics", "/health"}:
            event("http", getattr(request.state, "job_id", request.path_params.get("job_id")),
                  method=method, route=route, status=status, duration_s=elapsed)


@app.get("/metrics")
def scrape():
    return Response(generate_latest(metrics.registry), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.get("/health")
def health():
    try:
        with Session() as db:
            db.execute(text("SELECT 1"))
        with Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2) as client:
            client.ping()
    except Exception as exc:
        raise HTTPException(503, "Postgres or Redis unavailable") from exc
    return {"postgres": "ok", "redis": "ok"}


def submit(request, data, upload=None):
    if isinstance(data, dict):
        if not DEV_MODE:
            if data.get("max_tiles") is not None:
                raise HTTPException(400, "Partial slide caps (max_tiles) are disabled in clinical mode.")
            if data.get("backend", DEFAULT_BACKEND) != DEFAULT_BACKEND:
                raise HTTPException(400, "Backend overrides are disabled in clinical mode.")
        data.setdefault("backend", DEFAULT_BACKEND)
    try:
        submission = Submission.model_validate(data)
        path = slide_file(submission.slide_path)
    except (ValidationError, ValueError, OSError) as exc:
        raise HTTPException(422, "Invalid slide path, metadata, backend or tile limit") from exc
    filename = path.name
    if upload is not None:
        filename = Path(upload.filename).name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            shutil.copyfileobj(upload.file, stream, length=1024*1024)
    with Session() as db:
        job = Job(**submission.model_dump(exclude_none=True), slide_filename=filename)
        db.add(job)
        transition(db, job, Status.QUEUED, "Job accepted", backend=job.backend)
        request.state.job_id = job.id
        try:
            process_slide.apply_async(args=[str(job.id)], retry=False)
        except Exception as exc:
            db.refresh(job, with_for_update=True)
            if job.status == Status.QUEUED:
                job.error_message = "Could not enqueue job"
                transition(db, job, Status.FAILED, job.error_message)
            raise HTTPException(503, {"job_id": str(job.id), "error": "Queue unavailable"}) from exc
        return {"job_id": job.id}


@app.post("/api/jobs", status_code=202)
async def create_job(request: Request):
    content = request.headers.get("content-type", "").split(";")[0].lower()
    try:
        if content == "application/json":
            return await run_in_threadpool(submit, request, await request.json())
        if content == "multipart/form-data":
            async with request.form(max_files=1) as form:
                data = dict(form)
                upload = data.pop("file", None)
                if not isinstance(upload, UploadFile) or not (upload.filename or "").lower().endswith(".svs"):
                    raise HTTPException(422, "Expected an .svs file in field 'file'")
                data["slide_path"] = f"uploads/{uuid4()}.svs"
                if "patient_metadata" in data:
                    data["patient_metadata"] = json.loads(data["patient_metadata"])
                return await run_in_threadpool(submit, request, data, upload)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(422, "Invalid JSON") from exc
    raise HTTPException(415, "Expected JSON or multipart form data")


def job_query():
    return select(Job).options(selectinload(Job.job_events))


@app.get("/api/jobs", response_model=list[JobOut])
def jobs():
    with Session() as db:
        return db.scalars(job_query().order_by(Job.created_at.desc())).all()


@app.get("/api/jobs/{job_id}", response_model=JobOut)
def job_detail(job_id: UUID):
    with Session() as db:
        job = db.scalar(job_query().where(Job.id == job_id))
        if job is None:
            raise HTTPException(404, "Unknown job")
        return job


@contextmanager
def pyramid(job_id):
    with Session() as db:
        relative = db.scalar(select(Job.slide_path).where(Job.id == job_id))
    if not relative:
        raise HTTPException(404, "Unknown job")
    try:
        with openslide.OpenSlide(str(slide_file(relative))) as slide:
            yield DeepZoomGenerator(slide, tile_size=254, overlap=1)
    except (openslide.OpenSlideError, OSError, ValueError, IndexError) as exc:
        raise HTTPException(404, "Slide or tile unavailable") from exc


@app.get("/api/jobs/{job_id}/slide.dzi")
def descriptor(job_id: UUID):
    with pyramid(job_id) as dz:
        return Response(dz.get_dzi("jpeg"), media_type="application/xml")


@app.get("/api/jobs/{job_id}/slide_files/{level}/{col}_{row}.jpeg")
def tile(job_id: UUID, level: int, col: int, row: int):
    with pyramid(job_id) as dz:
        if not 0 <= level < dz.level_count:
            raise HTTPException(404, "Invalid level")
        nx, ny = dz.level_tiles[level]
        if not (0 <= col < nx and 0 <= row < ny):
            raise HTTPException(404, "Invalid tile")
        buf = io.BytesIO()
        dz.get_tile(level, (col, row)).save(buf, format="JPEG", quality=90)
        return Response(buf.getvalue(), media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})
