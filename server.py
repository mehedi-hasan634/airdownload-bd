#!/usr/bin/env python3
"""AirDownload BD backend — yt-dlp + ffmpeg.
Run:  pip install -r requirements.txt && python3 server.py
Env:  PORT (default 8080)
Only download media you own or have permission to download.
"""
import ipaddress, json, os, re, socket, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote
import yt_dlp

PORT = int(os.environ.get("PORT", "8080"))
MAX_SECONDS = 3 * 3600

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

def extract(url):
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 20, "retries": 2}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)

def qualities(info):
    best = {}
    for f in info.get("formats") or []:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        size = f.get("filesize") or f.get("filesize_approx") or 0
        if h not in best or size > (best[h].get("size") or 0):
            best[h] = {"height": h, "size": size or None}
    return [best[h] for h in sorted(best, reverse=True)]

def format_selector(q):
    if q == "audio-mp3" or q == "audio-m4a":
        return "bestaudio/best"
    if q == "best":
        return "bestvideo+bestaudio/best"
    h = int(q)
    return (f"bestvideo[height<={h}]+bestaudio/"
            f"best[height<={h}]/bestvideo+bestaudio/best")

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = urlparse(self.path)
        qs = parse_qs(p.query)
        url = (qs.get("url") or [""])[0]
        if p.path == "/api/health":
            return self.send_json(200, {"ok": True, "service": "AirDownload BD"})
        if p.path not in ("/api/info", "/api/download"):
            return self.send_json(404, {"error": "Not found"})
        if not url_ok(url):
            return self.send_json(400, {"error": "Link thik nai"})
        try:
            if p.path == "/api/info":
                info = extract(url)
                if (info.get("duration") or 0) > MAX_SECONDS:
                    return self.send_json(400, {"error": "Video onek boro (3 ghontar beshi)"})
                return self.send_json(200, {
                    "title": info.get("title"), "thumbnail": info.get("thumbnail"),
                    "duration": info.get("duration"), "uploader": info.get("uploader"),
                    "extractor": info.get("extractor_key"), "qualities": qualities(info)})
            # download
            q = (qs.get("quality") or ["best"])[0]
            if q not in ("best", "audio-mp3", "audio-m4a") and not re.fullmatch(r"\d{3,4}", q):
                return self.send_json(400, {"error": "Quality thik nai"})
            with tempfile.TemporaryDirectory() as td:
                opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
                        "socket_timeout": 30, "retries": 3,
                        "format": format_selector(q),
                        "outtmpl": os.path.join(td, "%(title).80s.%(ext)s"),
                        "merge_output_format": "mp4"}
                if q.startswith("audio"):
                    opts["postprocessors"] = [{
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3" if q == "audio-mp3" else "m4a",
                        "preferredquality": "192"}]
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                files = [os.path.join(td, f) for f in os.listdir(td)]
                if not files:
                    return self.send_json(502, {"error": "Download holo na"})
                path = max(files, key=os.path.getsize)
                name = os.path.basename(path)
                ext = os.path.splitext(name)[1].lower()
                ctype = {".mp4": "video/mp4", ".mp3": "audio/mpeg",
                         ".m4a": "audio/mp4", ".webm": "video/webm"}.get(ext, "application/octet-stream")
                size = os.path.getsize(path)
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Access-Control-Allow-Origin", "*")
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
        except Exception as e:
            msg = str(e).split("\n")[0][:220]
            try:
                self.send_json(502, {"error": msg or "Download holo na"})
            except Exception:
                pass

if __name__ == "__main__":
    print(f"AirDownload BD backend on :{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
