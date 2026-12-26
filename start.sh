#!/bin/sh
# PO-token server (sudhu container-er vitore)
node /opt/bgutil/server/build/main.js --port 4416 &
# Cloudflare WARP: 3ta alada identity/IP, port 1080/1081/1082.
# Ekta IP YouTube block korle onno IP diye race-e kaj hobe.
# Fail holeo server cholbe, sudhu oi lane thakbe na.
start_warp() {
  port=$1; endpoint=$2
  (
    dir=/tmp/warp$port; mkdir -p "$dir"; cd "$dir" || exit 1
    if wgcf register --accept-tos >/dev/null 2>&1 && wgcf generate >/dev/null 2>&1; then
      if [ -n "$endpoint" ]; then
        sed -i "s|^Endpoint = .*|Endpoint = $endpoint|" wgcf-profile.conf
      fi
      printf '\n[Socks5]\nBindAddress = 127.0.0.1:%s\n' "$port" >> wgcf-profile.conf
      exec wireproxy -c wgcf-profile.conf
    fi
  ) >/tmp/warp$port.log 2>&1 &
}
start_warp 1080 ""
start_warp 1081 "162.159.193.1:2408"
start_warp 1082 "162.159.192.1:2408"
exec python3 server.py
