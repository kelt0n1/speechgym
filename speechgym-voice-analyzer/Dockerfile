FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models/huggingface \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    VOICE_ANALYZER_ENABLE_WAVLM=true \
    VOICE_ANALYZER_TORCH_NUM_THREADS=1 \
    VOICE_ANALYZER_TORCH_INTEROP_THREADS=1 \
    VOICE_ANALYZER_MAX_CONCURRENT_ANALYSES=1 \
    VOICE_ANALYZER_UVICORN_WORKERS=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libsndfile1 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m pip install --no-cache-dir torch==2.3.1 torchaudio==2.3.1 --index-url https://download.pytorch.org/whl/cpu && \
    python -m pip install --no-cache-dir 'numpy<2' && \
    python -m pip install \
    --no-cache-dir \
    --timeout 300 \
    --retries 10 \
    --prefer-binary \
    -r requirements.txt

COPY app ./app
COPY voice_thresholds.yml ./voice_thresholds.yml

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${VOICE_ANALYZER_UVICORN_WORKERS:-1}"]

