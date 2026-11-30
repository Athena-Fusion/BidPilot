FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MOCK_MODE=true \
    BACKEND_HOST=0.0.0.0 \
    BACKEND_PORT=7860 \
    DATA_DIR=/app/backend/data \
    OUTPUT_DIR=/app/backend/data/outputs

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip 'setuptools>=84.1.0' \
    && python -m pip install --no-cache-dir -r /app/backend/requirements.txt

RUN useradd --create-home --uid 1000 bidpilot \
    && install -d -m 0700 -o bidpilot -g bidpilot /var/lib/bidpilot /var/lib/bidpilot/outputs /var/lib/bidpilot/uploads
COPY --chown=bidpilot:bidpilot backend /app/backend
USER bidpilot

EXPOSE 7860

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "7860"]
