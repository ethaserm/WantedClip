# FreeOpusClip as a website on Hugging Face Spaces (Docker).
# Runs on the free CPU hardware; if you switch the Space to a GPU it is used automatically.
FROM python:3.11-slim

# Build switches (the defaults are what you want on Hugging Face)
ARG INSTALL_APT=1
ARG WITH_CUDA=1

# ffmpeg cuts and encodes the clips; fonts-liberation is an Arial look-alike for the captions
RUN if [ "$INSTALL_APT" = "1" ]; then \
      apt-get update \
      && apt-get install -y --no-install-recommends ffmpeg fonts-liberation \
      && rm -rf /var/lib/apt/lists/*; \
    fi

# Hugging Face runs Spaces as user 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FREEOPUSCLIP_HOME=/home/user/data \
    FREEOPUSCLIP_DEFAULT_RES=720

WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --user -r requirements.txt \
    && if [ "$WITH_CUDA" = "1" ]; then pip install --user "nvidia-cublas-cu12" "nvidia-cudnn-cu12==9.*"; fi

COPY --chown=user . .

EXPOSE 7860
CMD ["bash", "space_start.sh"]
