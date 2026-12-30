FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-21-jre-headless bash ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 connector \
    && mkdir -p /app /data /downloads \
    && chown -R connector:connector /app /data

WORKDIR /app
COPY profitell_connect ./profitell_connect

USER connector

ENV PROFITELL_DOCKER=1 \
    PROFITELL_HOME=/data \
    PROFITELL_DOWNLOADS=/downloads \
    PYTHONUNBUFFERED=1

EXPOSE 5001

ENTRYPOINT ["python3", "-m", "profitell_connect"]
