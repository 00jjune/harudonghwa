FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app/BackEnd

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY BackEnd/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY BackEnd/*.py BackEnd/harness.txt ./
COPY FrontEnd/harudonghwa-frontend/ /app/FrontEnd/harudonghwa-frontend/

RUN mkdir -p data static

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
