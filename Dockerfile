FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app

# PyAV's binary wheel bundles FFmpeg codec libraries; no ffmpeg executable or GPU.
# Groq is accessed through httpx.
# Build fails if requirements cannot be installed or are incompatible.
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --only-binary=av -r requirements.txt \
    && python -m pip check

COPY app/ ./app/
COPY web/ ./web/
COPY run.py ./run.py

RUN useradd --create-home --uid 10001 appuser
USER appuser
EXPOSE 8000

# Bind 0.0.0.0 only inside the container. Compose publishes localhost on the host.
CMD ["python", "-m", "uvicorn", "app.public:app", "--host", "0.0.0.0", "--port", "8000"]
