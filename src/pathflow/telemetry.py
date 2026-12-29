"""Bounded, structured application logs. Never serialize slide or patient data."""
import json
import logging
import sys
from datetime import datetime, timezone


def configure_logs():
    logger = logging.getLogger("pathflow")
    # Celery wraps sys.stdout in a WARNING logger after startup.
    logger.handlers = [logging.StreamHandler(sys.__stdout__)]
    logger.propagate = False
    logger.setLevel(logging.INFO)


def event(name, job_id=None, **fields):
    logging.getLogger("pathflow").info(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": name, "job_id": str(job_id) if job_id else None, **fields,
    }))
