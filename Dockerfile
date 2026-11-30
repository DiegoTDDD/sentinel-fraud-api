FROM python:3.12-slim

# LightGBM needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[postgres]"

# Train the reference model at build time so the image is self-contained.
RUN sentinel train --n-customers 2000 --days 45 --seed 42 --out /app/artifacts/model.joblib

ENV SENTINEL_MODEL_PATH=/app/artifacts/model.joblib
EXPOSE 8000
# Hosting platforms (e.g. Render) set PORT; default to 8000 locally.
CMD ["sh", "-c", "exec uvicorn sentinel.api:get_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
