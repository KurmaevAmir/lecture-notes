FROM python:3.12-slim-bookworm

RUN apt-get update  \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core tzdata ca-certificates  \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./

COPY templates ./templates

USER 65534

CMD ["sh","-c","exec uvicorn ${MODE:-web}:app --host 0.0.0.0 --port ${PORT:-8080}"]
