FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1
COPY requirements-stack.txt .
RUN pip install --no-cache-dir uv && uv pip install --system --no-cache --torch-backend cpu torch==2.16.0+cpu -r requirements-stack.txt
RUN uv pip install --system --no-cache "prometheus-client>=0.21,<1"
COPY src/ src/
