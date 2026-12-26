#!/usr/bin/env python3
"""AirDownload BD backend v2 — yt-dlp + ffmpeg + PO-token provider.

YouTube fix (Dec 2026): Render-er datacenter IP theke YouTube
"Sign in to confirm you're not a bot" dito. Ekhon container-er vitore
bgutil PO-token server (127.0.0.1:4416) chole, yt-dlp plugin shekhan
theke token ney, ar Node.js JS-runtime hishebe use hoy (EJS challenge).
Tao fail korle onno player client diye abar try kore.

Env: PORT (default 8080), POT_BASE_URL (default http://127.0.0.1:4416)
Only download media you own or have permission to download.
"""
import ipaddress, json, os, re, socket, tempfile, threading, urllib.request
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
YT_CLIENT_CHAIN = [None, ["web", "mweb"], ["android_vr"], ["ios"], ["visionos"]]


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


def base_opts(clients=None):
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 25, "retries": 2,
            # Node container-e ache; YouTube JS challenge solve kore.
            "js_runtimes": {"node": {}},
            "extractor_args": {
                "youtubepot-bgutilhttp": {"base_url": [POT_BASE_URL]},
            }}
    if clients:
        opts["extractor_args"]["youtube"] = {"player_client": clients}
    return opts


def has_video_formats(info):
    return any(f.get("height") and f.get("vcodec") not in (None, "none")
               for f in info.get("formats") or [])


def extract(url):
    """Info nao; YouTube hole client chain diye fallback."""
    chain = YT_CLIENT_CHAIN if is_youtube(url) else [None]
    last_err = None
    for clients in chain:
        try:
            with yt_dlp.YoutubeDL(base_opts(clients)) as ydl:
                info = ydl.extract_info(url, download=False)
            if has_video_formats(info) or not is_youtube(url):
                return info
            last_err = Exception("Requested format is not available")
        except Exception as e:  # bot-block / format nai -> next client
            last_err = e
            if not retryable(e):
                break
    raise last_err or Exception("Video pawa gelo na")


def qualities(info):
    best = {}
    for f in info.get("formats") or []:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        if "m3u8" in (f.get("protocol") or ""):
            continue  # HLS size onek boro dekhay, DASH-i valo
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
    """Download koro; YouTube hole client chain fallback. File path return."""
    chain = YT_CLIENT_CHAIN if is_youtube(url) else [None]
    last_err = None
    for i, clients in enumerate(chain):
        sub = os.path.join(td, str(i))
        os.makedirs(sub, exist_ok=True)
        opts = base_opts(clients)
        opts.update({"socket_timeout": 30, "retries": 3,
                     "format": format_selector(q),
                     "outtmpl": os.path.join(sub, "%(title).80s.%(ext)s"),
                     "merge_output_format": "mp4"})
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
            if not retryable(e):
                break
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
        return "Server theke YouTube-e connect holo na — ektu pore abar try koro."
    if "unavailable" in low or "removed" in low or "not available" in low:
        return "Video ta pawa jacche na (delete/private hote pare)."
    if "copyright" in low:
        return "Copyright-er jonno ei video download block kora."
    return msg.split("\n")[0][:220] or "Download holo na"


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
                "ok": True, "service": "AirDownload BD",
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
    print(f"AirDownload BD backend v2 on :{PORT} (yt-dlp {yt_dlp.version.__version__})")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
