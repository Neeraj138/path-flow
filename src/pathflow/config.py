import os
from pathlib import Path

DATA = Path("/data")
REDIS_URL = os.environ["REDIS_URL"]


def slide_file(relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".svs":
        raise ValueError("Expected an .svs path relative to /data")
    resolved = (DATA / path).resolve()
    if not resolved.is_relative_to(DATA):
        raise ValueError("Slide outside /data")
    return resolved
