FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends pngquant \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

COPY scripts/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

ENTRYPOINT ["python", "scripts/build.py"]
