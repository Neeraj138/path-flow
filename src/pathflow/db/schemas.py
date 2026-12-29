from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .models import Backend, Status


class Patient(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    case_id: str | None = None
    patient_id: str | None = None
    age: int | None = Field(None, ge=0)
    psa: float | None = Field(None, ge=0)
    biopsy_site: str | None = None


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slide_path: str = Field(min_length=1)
    patient_metadata: Patient | None = None
    backend: Backend = Backend.onnx_cpu
    max_tiles: int | None = Field(None, gt=0)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    job_id: UUID
    status: Status
    attempt: int
    message: str
    metadata: dict = Field(validation_alias="details")
    created_at: datetime


class JobOut(Submission):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    slide_filename: str
    slide_sha256: str | None
    status: Status
    qc_result: dict | None
    risk_score: float | None
    tile_count: int
    tiles_payload: dict | None
    timings: dict
    model_version: str
    attempt: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    job_events: list[EventOut]
