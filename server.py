#!/usr/bin/env python3
"""Air Download backend v7 — yt-dlp + ffmpeg + PO-token provider.

YouTube fix (Dec 2026): Render-er datacenter IP theke YouTube
"Sign in to confirm you're not a bot" dito. Ekhon container-er vitore
bgutil PO-token server (127.0.0.1:4416) chole, yt-dlp plugin shekhan
theke token ney, ar Node.js JS-runtime hishebe use hoy (EJS challenge).
Tao fail korle onno player client diye abar try kore.

Env: PORT (default 8080), POT_BASE_URL (default http://127.0.0.1:4416)
Only download media you own or have permission to download.
"""
import base64, concurrent.futures, ipaddress, json, os, re, socket, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote
import yt_dlp

PORT = int(os.environ.get("PORT", "8080"))
POT_BASE_URL = os.environ.get("POT_BASE_URL", "http://127.0.0.1:4416")
MAX_SECONDS = 3 * 3600
# Free Render = 512MB RAM. Ekshathe beshi download hole OOM hobe.
SLOTS = threading.BoundedSemaphore(2)

# YouTube client fallback chain: prothome default (PO token shoho),
# fail korle onno client. None = yt-dlp default clients.
YT_CLIENT_CHAIN = [None, ["tv_downgraded"], ["web", "mweb"], ["android_vr"], ["ios"], ["visionos"]]
# Cloudflare WARP socks proxy (container-er vitore wireproxy). Render/Railway
# datacenter IP YouTube bot-block kore; WARP egress diye try hobe fallback-e.
# v7: 5 lane-e register throttle + RAM chap-e matro 1ta lane uthto
# (live warp_count:1). v5-er 3 lane-i stable chilo, tai abar 3.
WARP_PORTS = [1080, 1081, 1082]
_warp_cache = {"t": 0, "ports": []}
_warp_lock = threading.Lock()

def _probe_port(port):
    try:
        import socks  # PySocks
        sk = socks.socksocket(); sk.set_proxy(socks.SOCKS5, "127.0.0.1", port)
        sk.settimeout(3); sk.connect(("www.youtube.com", 443)); sk.close()
        return port
    except Exception:
        return None

def warp_ports(force=False):
    """Konta WARP socks proxy cholche (3ta alada identity/IP).
    v5: parallel probe (age sequential 4s x 3 = 12s lagto), negative
    result matro 10s cache (lane restart hole taratari dhora porbe),
    positive 30s cache."""
    now = time.time()
    ttl = 30 if _warp_cache["ports"] else 10
    if not force and now - _warp_cache["t"] < ttl:
        return list(_warp_cache["ports"])
    with _warp_lock:
        now = time.time()
        ttl = 30 if _warp_cache["ports"] else 10
        if not force and now - _warp_cache["t"] < ttl:
            return list(_warp_cache["ports"])
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(WARP_PORTS)) as ex:
            ports = [p for p in ex.map(_probe_port, WARP_PORTS) if p]
        _warp_cache.update(t=time.time(), ports=ports)
        return list(ports)

def warp_ok():
    return bool(warp_ports())

_lane_cooldown = {}
def lane_blocked(port):
    """v7: bot-block hole sudhu 3 minute cooldown, identity DELETE na.
    v6-te prottek block-e account delete + re-register hoto; register
    throttle-e lane ar uthto na (live test-e ek attempt porei
    warp_count 1 theke 0). WARP egress shared pool, notun identity-teo
    pray eki IP range ase — delete kore labh nai, khoti beshi."""
    _lane_cooldown[port] = time.time() + 180

def lane_ready(port):
    return _lane_cooldown.get(port, 0) < time.time()

def warp_invalidate():
    """Lane crash/block bujhlei cache fele dao, porer request-e re-probe."""
    _warp_cache["t"] = 0

def wait_for_warp(timeout=20):
    """WARP restart-er majhe request ashle ektu wait kore lane uthte dao.
    Direct IP diye YouTube emnitei block, tai wait korai labh."""
    deadline = time.time() + timeout
    ports = warp_ports()
    while not ports and time.time() < deadline:
        time.sleep(2)
        ports = warp_ports(force=True)
    return ports

_cookiefile = None
def cookiefile():
    """Optional: YT_COOKIES_B64 env-e throwaway account-er cookies.txt (base64).
    Main account kokhono na — account risk ache. Na dile kichu hobe na."""
    global _cookiefile
    if _cookiefile is not None:
        return _cookiefile or None
    raw = (os.environ.get("YT_COOKIES_B64", "")
           or os.environ.get("FB_COOKIES_B64", "")
           or os.environ.get("COOKIES_B64", ""))
    if not raw:
        _cookiefile = ""; return None
    try:
        fd, path = tempfile.mkstemp(suffix=".txt"); os.write(fd, base64.b64decode(raw)); os.close(fd)
        _cookiefile = path
    except Exception:
        _cookiefile = ""
    return _cookiefile or None


def url_ok(u):
    try:
        p = urlparse(u)
        if p.scheme not in ("http", "https") or not p.hostname:
            return False
        blocked = [ipaddress.ip_network(n) for n in
                   ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                    "127.0.0.0/8", "169.254.0.0/16", "::1/128", "fc00::/7", "fe80::/10")]
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if any(ip in net for net in blocked if ip.version == net.version):
                return False
        return True
    except Exception:
        return False


def is_youtube(url):
    host = (urlparse(url).hostname or "").lower()
    return host.endswith(("youtube.com", "youtu.be", "youtube-nocookie.com"))


def base_opts(clients=None, proxy=None):
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 15, "retries": 0, "extractor_retries": 0,
            # Node container-e ache; YouTube JS challenge solve kore.
            "js_runtimes": {"node": {}},
            "extractor_args": {
                "youtubepot-bgutilhttp": {"base_url": [POT_BASE_URL]},
                # v6: fetch_pot=always — auto-te player request token chara
                # jeto, YouTube bot-check korto. Ekhon prottek player/GVS
                # request-e PO token jabe.
                "youtube": {"fetch_pot": ["always"]},
            }}
    if clients:
        opts["extractor_args"]["youtube"]["player_client"] = clients
    if proxy:
        opts["proxy"] = proxy
    cf = cookiefile()
    if cf:
        opts["cookiefile"] = cf
    if os.environ.get("YTDLP_NO_CHECK_CERT"):
        opts["nocheckcertificate"] = True
    return opts


def has_video_formats(info):
    return any(f.get("height") and f.get("vcodec") not in (None, "none")
               for f in info.get("formats") or [])


def _fb_candidate(cand):
    """FB URL theke numeric video/post id ber kore watch URL banao."""
    cand = cand.replace("\\/", "/").replace("&amp;", "&")
    for pat in (r"/reel/(\d{8,})", r"[?&]v=(\d{8,})", r"/videos/(\d{8,})",
                r"/posts/[^/?#]+/(\d{8,})/?", r"/posts/(\d{8,})/?",
                r"story_fbid=(\d{8,})", r"/story\.php\?[^#]*fbid=(\d{8,})"):
        m = re.search(pat, cand)
        if m:
            return f"https://www.facebook.com/watch/?v={m.group(1)}"
    return None


def normalize_url(url):
    """Facebook share link (/share/v|/share/r|/share/p/CODE, fb.watch)
    ar posts/pfbid link yt-dlp-te 404 dey (live proof Dec 26:
    share/p/1Acw4KEkKM -> pfbid post URL -> HTTP 404).
    v7: facebookexternalhit/googlebot UA diye og:url poro (mobile UA
    400 dey), og:url-er sesher numeric id diye watch/?v=ID banao.
    Og:type video holeo kichu post login chara video dey na — tokhon
    friendly error asbe, raw ERROR dump na."""
    host = (urlparse(url).hostname or "").lower()
    path = urlparse(url).path or ""
    need = ((host.endswith("facebook.com") and ("/share/" in path or "pfbid" in path))
            or host in ("fb.watch", "fb.com")
            or host.endswith("vm.tiktok.com") or host.endswith("vt.tiktok.com"))
    if not need:
        return url
    uas = ["facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
           "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
           "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"]
    for ua in uas:
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": ua, "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=15) as r:
                final = r.geturl()
                html = r.read(900000).decode("utf-8", "ignore")
        except Exception:
            continue
        cands = (re.findall(r'property="og:url" content="([^"]+)"', html)
                 + re.findall(r'rel="canonical" href="([^"]+)"', html)
                 + [final])
        for cand in cands:
            got = _fb_candidate(cand)
            if got:
                return got
        h = html.replace("\\/", "/")
        for pat in (r'"video_id"\s*:\s*"?(\d{8,})', r'/reel/(\d{8,})',
                    r'watch/\?v=(\d{8,})', r'/videos/(\d{8,})'):
            m = re.search(pat, h)
            if m:
                return f"https://www.facebook.com/watch/?v={m.group(1)}"
        if "facebook" not in (urlparse(final).hostname or ""):
            return final
        if "/share/" not in (urlparse(final).path or "") and "pfbid" not in final:
            return final
    return url

_info_cache = {}
_cache_lock = threading.Lock()

def _extract_one(url, clients, proxy):
    with yt_dlp.YoutubeDL(base_opts(clients, proxy)) as ydl:
        info = ydl.extract_info(url, download=False)
    if is_youtube(url) and not has_video_formats(info):
        raise Exception("Requested format is not available")
    return info

def extract(url):
    """v6 YouTube: parallel race bad — 3ta ekshathe request burst hoye
    WARP IP flag hocchilo. Ekhon sequential gentle: ekta lane, ekta
    client, fail hole lane quarantine+identity rotate, 2s gap diye
    porer lane. Client order mweb/web_safari (PO token), tarpor
    android_vr/visionos/tv_downgraded. Sesh-e direct+POT."""
    url = normalize_url(url)
    now = time.time()
    with _cache_lock:
        hit = _info_cache.get(url)
        if hit and now - hit[0] < 900:
            return hit[1]
    if not is_youtube(url):
        # Facebook: watch form fail hole reel/videos form-o try koro.
        cands = [url]
        m = re.search(r"facebook\.com/watch/\?v=(\d{8,})", url)
        if m:
            cands += [f"https://www.facebook.com/reel/{m.group(1)}/",
                      f"https://www.facebook.com/video.php?v={m.group(1)}"]
        last = None
        for cand in cands:
            try:
                info = _extract_one(cand, None, None)
                break
            except Exception as e:
                last = e
                if not any(x in str(e).lower() for x in
                           ("no video found", "404", "registered users",
                            "unable to download webpage")):
                    raise
        else:
            raise last
        with _cache_lock:
            _info_cache[url] = (now, info, (None, None))
        return info
    ports = [p for p in wait_for_warp() if lane_ready(p)] or wait_for_warp(timeout=5)
    # v7 client order: mweb/web_safari PO-token support kore, age era.
    # visionos POT chara age giye lane burn korto, tai sesh-e.
    attempts = [(["mweb"], f"socks5://127.0.0.1:{p}", p) for p in ports]
    if ports:
        attempts += [(["web_safari"], f"socks5://127.0.0.1:{ports[0]}", ports[0]),
                     (["android_vr"], f"socks5://127.0.0.1:{ports[0]}", ports[0])]
    attempts += [(["mweb"], None, None), (["android_vr"], None, None),
                 (["visionos"], None, None)]  # direct + POT sesh chesta
    last_err = None
    for i, (cl, proxy, port) in enumerate(attempts):
        if i:
            time.sleep(1.5)
        try:
            info = _extract_one(url, cl, proxy)
        except Exception as e:
            last_err = e
            if port and is_bot_block(e):
                lane_blocked(port)
            if not retryable(e):
                break
            continue
        with _cache_lock:
            _info_cache[url] = (time.time(), info, (cl, proxy))
        return info
    warp_invalidate()
    raise last_err or Exception("Video pawa gelo na")

def is_bot_block(e):
    low = str(e).lower()
    return "sign in to confirm" in low or "not a bot" in low or "http error 429" in low

def qualities(info):
    best = {}
    for f in info.get("formats") or []:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        if "m3u8" in (f.get("protocol") or "") and any(
                g.get("height") == h and "m3u8" not in (g.get("protocol") or "")
                for g in info.get("formats") or []):
            continue  # DASH thakle HLS bad; sudhu HLS hole (X) rekhe dao
        size = f.get("filesize") or f.get("filesize_approx") or 0
        if h not in best or size > (best[h].get("size") or 0):
            best[h] = {"height": h, "size": size or None}
    return [best[h] for h in sorted(best, reverse=True)]


def format_selector(q):
    if q in ("audio-mp3", "audio-m4a"):
        return "bestaudio[ext=m4a]/bestaudio/best"
    if q == "best":
        return ("bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/best")
    h = int(q)
    return (f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/"
            f"bestvideo[height<={h}]+bestaudio/"
            f"best[height<={h}]/bestvideo+bestaudio/best")


def download(url, q, td):
    """Download: info-te jeta kaj koreche sheta age, tarpor onno WARP lane."""
    url = normalize_url(url)
    if is_youtube(url):
        attempts = []
        with _cache_lock:
            hit = _info_cache.get(url)
        if hit:
            attempts.append(hit[2])
        for p in [x for x in wait_for_warp() if lane_ready(x)]:
            attempts.append((["mweb"], f"socks5://127.0.0.1:{p}"))
        attempts += [(["web_safari"], None), (["mweb"], None),
                     (["android_vr"], None)]
        seen, uniq = set(), []
        for a in attempts:
            key = (tuple(a[0]) if a[0] else None, a[1])
            if key not in seen:
                seen.add(key); uniq.append(a)
        attempts = uniq
    else:
        attempts = [(None, None)]
    last_err = None
    for i, (clients, proxy) in enumerate(attempts):
        sub = os.path.join(td, str(i))
        os.makedirs(sub, exist_ok=True)
        opts = base_opts(clients, proxy)
        opts.update({"socket_timeout": 30, "retries": 3,
                     "format": format_selector(q),
                     "outtmpl": os.path.join(sub, "%(title).80s.%(ext)s"),
                     "merge_output_format": "mp4",
                     "concurrent_fragment_downloads": 2})
        if q.startswith("audio"):
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3" if q == "audio-mp3" else "m4a",
                "preferredquality": "192"}]
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(url, download=True)
            files = [os.path.join(sub, f) for f in os.listdir(sub)
                     if not f.endswith((".part", ".ytdl"))]
            if files:
                return max(files, key=os.path.getsize)
            last_err = Exception("Download holo na")
        except Exception as e:
            last_err = e
            if proxy and is_bot_block(e):
                m = re.search(r":(\d+)$", proxy)
                if m: lane_blocked(int(m.group(1)))
            if not retryable(e):
                break
    warp_invalidate()
    raise last_err or Exception("Download holo na")


def retryable(e):
    """Sudhu bot-block / format problem-e onno client try koro.
    Network/SSL error-e chain chaliye somoy nosto na."""
    low = str(e).lower()
    return any(s in low for s in (
        "sign in to confirm", "not a bot", "format is not available",
        "no video formats", "http error 403", "http error 429"))


def friendly_error(e):
    msg = str(e)
    low = msg.lower()
    if "sign in to confirm" in low or "not a bot" in low:
        return ("YouTube server-ke bot mone kore block koreche. "
                "Ektu pore abar try koro, na hole onno video link dao.")
    if "private" in low or "login" in low or "sign in" in low:
        return "Ei video private / login lage — download hobe na."
    if "confirm your age" in low or "age-restricted" in low or "age restricted" in low:
        return "Ei video age-restricted — login chara download hobe na."
    if "ssl" in low or "timed out" in low or "connection" in low:
        return "Server theke connect holo na — ektu pore abar try koro."
    if "format is not available" in low or "no video formats" in low:
        return "YouTube ekhon ei video-r format dicche na — ektu pore abar try koro."
    if "unavailable" in low or "removed" in low or "not available" in low:
        return "Video ta pawa jacche na (delete/private hote pare)."
    if "unsupported url" in low:
        return "Ei link type support kore na — video khule Share > Copy link diye abar dao."
    if "copyright" in low:
        return "Copyright-er jonno ei video download block kora."
    if "facebook" in low or "no video found" in low or "registered users" in low:
        return ("Facebook ei video login chara server-ke dicche na. "
                "Public page-er video hole onno link diye try koro; "
                "ei post-ta login chara download hobe na.")
    if "404" in low or "not found" in low:
        return "Link-er video pawa gelo na — link thik ache kina dekho, abar try koro."
    print("extract error:", msg.split("\n")[0][:300], flush=True)
    return "Download holo na — link ta public video kina dekho, abar try koro."


def pot_ok():
    try:
        with urllib.request.urlopen(POT_BASE_URL + "/ping", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Expose-Headers", "Content-Disposition")

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def send_json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = urlparse(self.path)
        qs = parse_qs(p.query)
        url = (qs.get("url") or [""])[0]
        if p.path in ("/", "/api/health"):
            return self.send_json(200, {
                "ok": True, "service": "Air Download", "version": 7, "warp": warp_ok(), "warp_count": len(warp_ports()), "warp_ports": warp_ports(), "cookies": bool(cookiefile()),
                "yt_dlp": yt_dlp.version.__version__, "pot_server": pot_ok()})
        if p.path not in ("/api/info", "/api/download"):
            return self.send_json(404, {"error": "Not found"})
        if not url_ok(url):
            return self.send_json(400, {"error": "Link thik nai"})
        if not SLOTS.acquire(blocking=False):
            return self.send_json(429, {
                "error": "Server ekhon busy — 1 minute pore abar try koro."})
        try:
            if p.path == "/api/info":
                info = extract(url)
                if (info.get("duration") or 0) > MAX_SECONDS:
                    return self.send_json(400, {"error": "Video onek boro (3 ghontar beshi)"})
                return self.send_json(200, {
                    "title": info.get("title"), "thumbnail": info.get("thumbnail"),
                    "duration": info.get("duration"), "uploader": info.get("uploader"),
                    "extractor": info.get("extractor_key"), "qualities": qualities(info)})
            q = (qs.get("quality") or ["best"])[0]
            if q not in ("best", "audio-mp3", "audio-m4a") and not re.fullmatch(r"\d{3,4}", q):
                return self.send_json(400, {"error": "Quality thik nai"})
            with tempfile.TemporaryDirectory() as td:
                path = download(url, q, td)
                name = os.path.basename(path)
                ext = os.path.splitext(name)[1].lower()
                ctype = {".mp4": "video/mp4", ".mp3": "audio/mpeg",
                         ".m4a": "audio/mp4", ".webm": "video/webm"}.get(
                             ext, "application/octet-stream")
                size = os.path.getsize(path)
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.cors()
                self.send_header("Content-Length", str(size))
                self.send_header("Content-Disposition",
                                 f"attachment; filename*=UTF-8''{quote(name)}")
                self.end_headers()
                with open(path, "rb") as fh:
                    while True:
                        chunk = fh.read(1024 * 256)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self.send_json(502, {"error": friendly_error(e)})
            except Exception:
                pass
        finally:
            SLOTS.release()


if __name__ == "__main__":
    print(f"Air Download backend v7 on :{PORT} (yt-dlp {yt_dlp.version.__version__})")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
