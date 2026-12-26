# Air Download backend v3
# Stage 1: bgutil PO-token server build (YouTube bot-block bypass)
FROM node:22-slim AS potbuild
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && git clone --single-branch --branch 2.0.2 \
       https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /pot \
    && cd /pot/server && npm ci && npx tsc && npm prune --omit=dev

# Stage 2: Python backend + Node (JS runtime + PO-token) + ffmpeg + WARP
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && curl -sL -o /usr/local/bin/wgcf https://github.com/ViRb3/wgcf/releases/download/v2.2.22/wgcf_2.2.22_linux_amd64 \
    && chmod +x /usr/local/bin/wgcf \
    && curl -sL https://github.com/pufferffish/wireproxy/releases/download/v1.0.9/wireproxy_linux_amd64.tar.gz \
       | tar xz -C /usr/local/bin wireproxy \
    && chmod +x /usr/local/bin/wireproxy
COPY --from=potbuild /usr/local/bin/node /usr/local/bin/node
COPY --from=potbuild /pot/server /opt/bgutil/server
WORKDIR /app
COPY requirements.txt server.py start.sh ./
RUN pip install --no-cache-dir -r requirements.txt && chmod +x start.sh
CMD ["./start.sh"]
