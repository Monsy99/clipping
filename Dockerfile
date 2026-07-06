FROM python:3.11-slim

# System deps for OpenCV and font rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# For Impact font (better-looking captions):
# Add the ttf-mscorefonts-installer package or copy Impact.ttf into the image.
# fonts-liberation is used as a free fallback — set CAPTION_FONT=Liberation Sans Bold in .env.

WORKDIR /app

# Install uv for fast dependency installation
RUN pip install --no-cache-dir uv

# Copy project definition first (cache layer)
COPY pyproject.toml ./
COPY src/ src/

# Install all dependencies into the system Python (no venv needed in Docker)
RUN uv pip install --system -e .

# Pre-download the static ffmpeg binary so the first job doesn't pay the download cost
RUN python -c "from static_ffmpeg import run; run.get_or_fetch_platform_executables_else_raise()"

# Default: run the API server
# Override in docker-compose / Railway with the worker command
CMD ["uvicorn", "clipforge.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
