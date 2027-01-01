#!/usr/bin/env python3
"""Minimal photo frame server: serves a slideshow page and resized images."""
import json, os, random, signal, sys, threading, time, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from PIL import Image, ImageOps

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.expanduser(os.environ.get("PHOTOFRAME_DATA", "~/photoframe"))
PHOTOS = os.environ.get("PHOTOFRAME_PHOTOS", os.path.join(DATA, "photos"))
CACHE = os.environ.get("PHOTOFRAME_CACHE", os.path.join(DATA, "cache"))
PORT = int(os.environ.get("PHOTOFRAME_PORT", os.environ.get("PORT", "8080")))
RECURSIVE = os.environ.get("PHOTOFRAME_RECURSIVE", "1") == "1"
EXTS = (".jpg", ".jpeg", ".png", ".webp")
GEO = os.environ.get("PHOTOFRAME_GEO", "1") == "1"          # place names + map tiles
LANG = os.environ.get("PHOTOFRAME_LANG", "de")
HOME_CC = os.environ.get("PHOTOFRAME_HOME_COUNTRY", "de")   # country code hidden in place names
UA = "photoframe/1.0 (+https://github.com/heinzel8/photoframe)"
STATIC = {"leaflet.js": "application/javascript", "leaflet.css": "text/css"}
lock = threading.Lock()


def list_photos():
    """Photo paths relative to PHOTOS, optionally including subfolders."""
    if not RECURSIVE:
        return sorted(f for f in os.listdir(PHOTOS) if f.lower().endswith(EXTS))
    out = []
    for root, dirs, files in os.walk(PHOTOS):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        rel = os.path.relpath(root, PHOTOS)
        for f in files:
            if f.lower().endswith(EXTS) and not f.startswith("."):
                out.append(f if rel == "." else os.path.join(rel, f))
    return sorted(out)


def resized(name, w, h):
    src = os.path.join(PHOTOS, name)
    key = os.path.splitext(name)[0].replace(os.sep, "__")
    out = os.path.join(CACHE, f"{key}_{w}x{h}.jpg")
    with lock:
        if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((w, h), Image.LANCZOS)
                im.save(out, "JPEG", quality=85, optimize=True, progressive=True)
    return out


_meta = {}
_places = None
_geo_lock = threading.Lock()
_last_geo = [0.0]


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read()


def gps(ex):
    """(lat, lon) from EXIF GPS IFD, or None."""
    g = ex.get_ifd(0x8825)
    try:
        dms = lambda v: float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
        lat, lon = dms(g[2]), dms(g[4])
        if g.get(1) == "S": lat = -lat
        if g.get(3) == "W": lon = -lon
        if lat == 0 and lon == 0:
            return None
        return round(lat, 6), round(lon, 6)
    except Exception:
        return None


def place(lat, lon):
    """Place name via OSM Nominatim, cached on disk (~100 m grid)."""
    global _places
    key = f"{lat:.3f},{lon:.3f}"
    path = os.path.join(CACHE, "places.json")
    with _geo_lock:
        if _places is None:
            try:
                with open(path) as f: _places = json.load(f)
            except Exception:
                _places = {}
        if key in _places:
            return _places[key]
        wait = 1.1 - (time.time() - _last_geo[0])   # Nominatim: max 1 req/s
        if wait > 0: time.sleep(wait)
        _last_geo[0] = time.time()
        try:
            url = (f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=14"
                   f"&lat={lat}&lon={lon}&accept-language={LANG}")
            a = json.loads(_fetch(url)).get("address", {})
        except Exception:
            return None                              # don't cache failures
        local = next((a[k] for k in ("village", "town", "city", "municipality",
                                      "hamlet", "suburb") if k in a), None)
        region = next((a[k] for k in ("county", "state") if k in a), None)
        cc = a.get("country_code")
        country = a.get("country") if cc and cc != HOME_CC else None
        name = ", ".join(x for x in (local, region, country) if x)
        _places[key] = name or None
        tmp = path + ".tmp"
        with open(tmp, "w") as f: json.dump(_places, f, ensure_ascii=False, indent=0)
        os.replace(tmp, path)
        return _places[key]


def tile(z, x, y):
    """OSM tile, proxied and cached on disk."""
    out = os.path.join(CACHE, "tiles", str(z), str(x), f"{y}.png")
    if not os.path.exists(out):
        data = _fetch(f"https://tile.openstreetmap.org/{z}/{x}/{y}.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out + ".tmp", "wb") as f: f.write(data)
        os.replace(out + ".tmp", out)
    return out


def meta(name):
    """Date taken, size and camera for one photo (cached by mtime)."""
    src = os.path.join(PHOTOS, name)
    st = os.stat(src)
    hit = _meta.get(name)
    if hit and hit[0] == st.st_mtime and (hit[1]["place"] or hit[1]["lat"] is None or not GEO):
        return hit[1]
    info = {"name": name, "bytes": st.st_size, "date": None, "camera": None,
            "width": None, "height": None, "lat": None, "lon": None, "place": None}
    try:
        with Image.open(src) as im:
            info["width"], info["height"] = ImageOps.exif_transpose(im).size
            ex = im.getexif()
            sub = ex.get_ifd(0x8769)
            d = sub.get(36867) or ex.get(306)  # DateTimeOriginal, DateTime
            if d:
                info["date"] = str(d).strip()
            cam = " ".join(str(ex.get(t, "")).strip() for t in (271, 272)).strip()
            info["camera"] = cam or None
            pos = gps(ex)
            if pos:
                info["lat"], info["lon"] = pos
    except Exception:
        pass
    if GEO and info["lat"] is not None:
        info["place"] = place(info["lat"], info["lon"])
    if not info["date"]:
        import time
        info["date"] = time.strftime("%Y:%m:%d %H:%M:%S", time.localtime(st.st_mtime))
    _meta[name] = (st.st_mtime, info)
    return info


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype, cache=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            with open(os.path.join(BASE, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if u.path == "/api/list":
            files = list_photos()
            if q.get("shuffle", ["1"])[0] == "1":
                random.shuffle(files)
            return self.send(200, json.dumps(files).encode(), "application/json")
        if u.path.startswith("/api/meta/"):
            name = unquote(u.path[10:])
            if name not in list_photos():
                return self.send(404, b"not found", "text/plain")
            return self.send(200, json.dumps(meta(name)).encode(), "application/json")
        if u.path.startswith("/static/"):
            f = u.path[8:]
            if f not in STATIC:
                return self.send(404, b"not found", "text/plain")
            with open(os.path.join(BASE, "static", f), "rb") as fh:
                return self.send(200, fh.read(), STATIC[f], cache=True)
        if u.path.startswith("/tiles/"):
            parts = u.path[7:].removesuffix(".png").split("/")
            try:
                z, x, y = (int(v) for v in parts)
                assert GEO and 0 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z
                with open(tile(z, x, y), "rb") as fh:
                    return self.send(200, fh.read(), "image/png", cache=True)
            except Exception:
                return self.send(404, b"no tile", "text/plain")
        if u.path.startswith("/img/"):
            name = unquote(u.path[5:])
            if name not in list_photos():
                return self.send(404, b"not found", "text/plain")
            w = max(100, min(4000, int(q.get("w", ["1280"])[0])))
            h = max(100, min(4000, int(q.get("h", ["800"])[0])))
            with open(resized(name, w, h), "rb") as f:
                return self.send(200, f.read(), "image/jpeg", cache=True)
        self.send(404, b"not found", "text/plain")

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # clean stop as PID 1 in Docker
    os.makedirs(CACHE, exist_ok=True)
    print(f"Photos: {PHOTOS}\nCache:  {CACHE}\nServing on http://0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
