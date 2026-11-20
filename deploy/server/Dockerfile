# WantedClip on a server that runs all the time (your phone is the window onto it).
# Build from the app folder:   docker build -f deploy/server/Dockerfile -t wantedclip .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WANTEDCLIP_HOME=/data \
    DENO_INSTALL=/usr/local

# ffmpeg cuts and encodes; fonts-liberation is an Arial look-alike for the captions; deno is the JavaScript helper YouTube downloads need now
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-liberation curl unzip ca-certificates \
    && curl -fsSL https://deno.land/install.sh | sh \
    && apt-get purge -y unzip && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt "yt-dlp[default]"

COPY . .
RUN chmod +x deploy/server/start.sh

# everything that matters (projects, recordings, settings, your YouTube login, cookies.txt) lives here, outside the container
VOLUME /data
EXPOSE 8795
CMD ["bash", "deploy/server/start.sh"]
