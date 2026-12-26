# AirDownload BD backend v2
# Stage 1: bgutil PO-token server build (YouTube bot-block bypass)
FROM node:22-slim AS potbuild
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && git clone --single-branch --branch 2.0.2 \
       https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /pot \
    && cd /pot/server && npm ci && npx tsc && npm prune --omit=dev

# Stage 2: Python backend + Node (JS runtime + PO-token server) + ffmpeg
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=potbuild /usr/local/bin/node /usr/local/bin/node
COPY --from=potbuild /pot/server /opt/bgutil/server
WORKDIR /app
COPY requirements.txt server.py start.sh ./
RUN pip install --no-cache-dir -r requirements.txt && chmod +x start.sh
CMD ["./start.sh"]
