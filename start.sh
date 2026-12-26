#!/bin/sh
# Air Download v6 — supervisor shoho start.
#
# v4 problem: WARP lane ekbar fail/crash korle ar restart hoto na.
# 3ta wgcf register ekshathe cholay Cloudflare throttle korte pare,
# wireproxy crash korleo lane chirotore dead thakto (live warp_count: 0).
#
# v5 fix:
#  - Prottek WARP lane-e restart loop + backoff (5s -> 60s)
#  - Lane gula stagger kore start (0s / 8s / 16s), ekshathe register na
#  - wgcf account ekbar hole reuse, bar bar register na
#  - Endpoint rotate: default -> 162.159.193.1 -> 162.159.192.1
#    (ekta endpoint handshake na hole porer try-te onnota)
#  - Watchdog: tunnel diye probe fail hole (3 bar) wireproxy restart
#  - PO-token node server-o crash korle restart
#  - Log container stdout-e, Render log-e dekha jabe
#
# Env knobs (test-er jonno, production-e default-i thakbe):
#  WARP_PORTS_LIST, WARP_STAGGER, WARP_PROBE_INTERVAL, WARP_BASE

WARP_PORTS_LIST=${WARP_PORTS_LIST:-"1080 1081 1082 1083 1084"}
WARP_STAGGER=${WARP_STAGGER:-8}
WARP_PROBE_INTERVAL=${WARP_PROBE_INTERVAL:-30}
probe_count=0
WARP_BASE=${WARP_BASE:-/tmp}
BACKOFF_START=${WARP_BACKOFF_START:-5}

log() { echo "[$(date +%H:%M:%S)] $*"; }

# ---- PO-token server: crash korle restart ----
(
  while :; do
    node /opt/bgutil/server/build/main.js --port 4416
    log "node bondho hoyeche, 3s pore restart"
    sleep 3
  done
) 2>&1 | sed -u 's/^/[pot] /' &

# ---- Ekta WARP lane-er supervisor ----
warp_lane() {
  port=$1
  dir="$WARP_BASE/warp$port"
  mkdir -p "$dir" || return 1
  cd "$dir" || return 1
  backoff=$BACKOFF_START
  attempt=0
  while :; do
    attempt=$((attempt + 1))
    # Endpoint rotation: attempt onujayi ghure.
    case $((attempt % 3)) in
      1) endpoint="" ;;                        # wgcf default
      2) endpoint="162.159.193.1:2408" ;;
      0) endpoint="162.159.192.1:2408" ;;
    esac

    # Account na thakle register; thakle reuse (throttle kom).
    if [ ! -f wgcf-account.toml ]; then
      if ! wgcf register --accept-tos >/dev/null 2>&1; then
        log "[warp$port] wgcf register fail (attempt $attempt), ${backoff}s pore abar"
        sleep "$backoff"
        backoff=$((backoff * 2)); [ "$backoff" -gt 60 ] && backoff=60
        continue
      fi
      log "[warp$port] wgcf account toiri"
    fi

    # Profile prottekbar notun kore generate, jate [Socks5] duplicate na hoy.
    rm -f wgcf-profile.conf
    if ! wgcf generate >/dev/null 2>&1 || [ ! -f wgcf-profile.conf ]; then
      log "[warp$port] wgcf generate fail (attempt $attempt), ${backoff}s pore abar"
      sleep "$backoff"
      backoff=$((backoff * 2)); [ "$backoff" -gt 60 ] && backoff=60
      continue
    fi
    if [ -n "$endpoint" ]; then
      sed -i "s|^Endpoint = .*|Endpoint = $endpoint|" wgcf-profile.conf
    fi
    printf '\n[Socks5]\nBindAddress = 127.0.0.1:%s\n' "$port" >> wgcf-profile.conf

    log "[warp$port] wireproxy start (attempt $attempt, endpoint ${endpoint:-default})"
    started=$(date +%s)
    wireproxy -c wgcf-profile.conf &
    wp_pid=$!

    # Watchdog: process beche ache kina + tunnel diye ashole jay kina.
    fails=0
    while kill -0 "$wp_pid" 2>/dev/null; do
      # v6: server bot-block pele rotate file banay — identity bodle dao
      if [ -f "/tmp/warp$port.rotate" ]; then
        rm -f "/tmp/warp$port.rotate"
        log "[warp$port] bot-block, identity rotate korchi"
        kill "$wp_pid" 2>/dev/null
        rm -f wgcf-account.toml wgcf-profile.conf
        break
      fi
      sleep 5
      kill -0 "$wp_pid" 2>/dev/null || break
      probe_count=$((probe_count + 1))
      [ $((probe_count % 6)) -ne 0 ] && continue
      if curl -s -o /dev/null -m 8 --socks5-hostname "127.0.0.1:$port" \
           https://www.cloudflare.com/cdn-cgi/trace 2>/dev/null; then
        fails=0
        backoff=$BACKOFF_START
      else
        fails=$((fails + 1))
        log "[warp$port] tunnel probe fail $fails/3"
        if [ "$fails" -ge 3 ]; then
          log "[warp$port] tunnel dead mone hocche, wireproxy restart korchi"
          kill "$wp_pid" 2>/dev/null
          break
        fi
      fi
    done
    wait "$wp_pid" 2>/dev/null
    ran=$(( $(date +%s) - started ))
    log "[warp$port] wireproxy bondho (cholche ${ran}s)"
    # Onek khon bhalo cholle backoff reset; taratari crash hole backoff barbe.
    if [ "$ran" -ge 120 ]; then backoff=$BACKOFF_START; fi
    sleep "$backoff"
    backoff=$((backoff * 2)); [ "$backoff" -gt 60 ] && backoff=60
  done
}

# Lane gula stagger kore start — ekshathe 3ta register na.
delay=0
for port in $WARP_PORTS_LIST; do
  ( sleep "$delay"; warp_lane "$port" ) 2>&1 | sed -u "s/^/[lane$port] /" &
  delay=$((delay + WARP_STAGGER))
done

log "[main] Air Download v6 server start"
exec python3 server.py
