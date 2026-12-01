ARG BUILD_FROM=ghcr.io/home-assistant/amd64-base-debian:bookworm
FROM $BUILD_FROM

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates libatomic1 \
 && rm -rf /var/lib/apt/lists/*

# Real Google Chrome: Agora's H.264 video needs its codecs
RUN python3 -m venv /venv \
 && /venv/bin/pip install --no-cache-dir aiohttp playwright \
 && /venv/bin/playwright install --with-deps chrome

COPY netvue_client.py vigil_bridge.py service.py /app/
COPY run.sh /run.sh
RUN chmod +x /run.sh
CMD ["/run.sh"]
