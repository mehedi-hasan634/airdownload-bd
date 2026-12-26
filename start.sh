#!/bin/sh
# PO-token server (sudhu container-er vitore)
node /opt/bgutil/server/build/main.js --port 4416 &
# Cloudflare WARP socks proxy — YouTube datacenter-IP block-er fallback.
# Fail holeo server cholbe, sudhu WARP fallback thakbe na.
(
  cd /tmp && mkdir -p warp && cd warp
  if wgcf register --accept-tos >/dev/null 2>&1 && wgcf generate >/dev/null 2>&1; then
    printf '\n[Socks5]\nBindAddress = 127.0.0.1:1080\n' >> wgcf-profile.conf
    exec wireproxy -c wgcf-profile.conf
  fi
) >/tmp/warp.log 2>&1 &
exec python3 server.py
