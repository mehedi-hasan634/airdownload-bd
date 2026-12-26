AirDownload BD
==============
site/index.html  -> website (Cloudflare Pages-e live)
server/          -> download engine (yt-dlp + ffmpeg)

KENO SERVER LAGBE?
Website sudhu design. Asol download-er kaj kore server.
Cloudflare Pages-e server chalano jay na, tai backend alada jaygay chalate hobe:
- Nijer PC-te test:  cd server && pip install -r requirements.txt && python3 server.py
  Tarpor website-e ⚙ Server button-e http://localhost:8080 bosao.
- Sobar jonno live: Render / Railway / VPS-e server folder deploy kore,
  sei address website-er ⚙ Server-e bosao (ekbar bosalei mone thakbe).

QUALITY
360p, 480p, 720p, 1080p, 1440p, 4K (2160p) — original video-te joto ache totoi.
Audio MP3 ar M4A-o ache.

SOTTI KOTHA
- Platform (YouTube/TikTok/Facebook) majhe majhe block korte pare.
  Tokhon yt-dlp update korlei beshirbhag somoy thik hoy: pip install -U yt-dlp
- Private / login-lage emon video download hobe na.
- Sudhu nijer video ba permission ache emon video download koro.
