#!/usr/bin/env python3
"""Minimal photo frame server: serves a slideshow page and resized images."""
import json, os, random, signal, sys, threading, time, urllib.parse, urllib.request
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
_backoff = [0.0]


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


def _km(lat1, lon1, lat2, lon2):
    import math
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


PEAK_KM = float(os.environ.get("PHOTOFRAME_PEAK_KM", "0.4"))   # max distance to a summit
# max distance (km) from a place node to still count as "in" the place
_RADIUS = {"city": 5.0, "town": 2.5, "village": 1.2}
OVERPASS = os.environ.get("PHOTOFRAME_OVERPASS", "https://overpass-api.de/api/interpreter")


def _overpass(lat, lon):
    """Named peaks and settlements around a point (one Overpass request, max 1 req/s)."""
    q = (f"[out:json][timeout:20];("
         f"node(around:{int(PEAK_KM * 1000)},{lat},{lon})[natural=peak][name];"
         f'node(around:20000,{lat},{lon})[place~"^(city|town|village)$"][name];'
         f");out;")
    wait = 1.1 - (time.time() - _last_geo[0])
    if wait > 0:
        time.sleep(wait)
    _last_geo[0] = time.time()
    req = urllib.request.Request(OVERPASS, data=urllib.parse.urlencode({"data": q}).encode(),
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read()).get("elements", [])


def _label(lat, lon, els):
    def name(t):
        return t.get(f"name:{LANG}") or t.get("name")
    peaks, places = [], []
    for e in els:
        t = e.get("tags", {})
        d = _km(lat, lon, e["lat"], e["lon"])
        (peaks if t.get("natural") == "peak" else places).append((d, t))
    if peaks:                                        # at or close to a summit
        d, t = min(peaks, key=lambda x: x[0])
        ele = t.get("ele", "").replace(",", ".").split(" ")[0]
        try:
            return f"{name(t)} ({round(float(ele))} m)"
        except ValueError:
            return name(t)
    if not places:
        return None
    inside = [(d, t) for d, t in places if d <= _RADIUS[t["place"]]]
    for kinds in (("city", "town"), ("village",)):   # prefer the town/city you are in
        hit = [(d, t) for d, t in inside if t["place"] in kinds]
        if hit:
            return name(min(hit, key=lambda x: x[0])[1])
    big = [(d, t) for d, t in places if t["place"] in ("town", "city")]
    d, t = min(big or places, key=lambda x: x[0])
    return "close to " + name(t)


def place(lat, lon):
    """Peak, city/town/village, or "close to <town>". Cached on disk (~100 m grid)."""
    global _places
    key = f"{lat:.3f},{lon:.3f}"
    path = os.path.join(CACHE, "places-v4.json")
    with _geo_lock:
        if _places is None:
            try:
                with open(path) as f:
                    _places = json.load(f)
            except Exception:
                _places = {}
        if key in _places:
            return _places[key]
        if time.time() < _backoff[0]:
            return None
        try:
            label = _label(lat, lon, _overpass(lat, lon))
        except Exception as e:
            print(f"place lookup failed: {e}", flush=True)
            if "429" in str(e) or "504" in str(e):
                _backoff[0] = time.time() + 60        # Overpass busy: pause lookups
            return None                               # don't cache failures
        _places[key] = label
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_places, f, ensure_ascii=False, indent=0)
        os.replace(tmp, path)
        return label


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


_index = {}                      # name -> [mtime, date, portrait]
_index_lock = threading.Lock()
_index_busy = [False]


def _index_path():
    return os.path.join(CACHE, "index-v1.json")


def _scan(names):
    """Read date taken and orientation of new or changed photos (slow part, runs in a thread)."""
    changed = 0
    for n in names:
        try:
            mt = os.path.getmtime(os.path.join(PHOTOS, n))
        except OSError:
            continue
        hit = _index.get(n)
        if hit and hit[0] == mt:
            continue
        date, portrait = None, None
        try:
            with Image.open(os.path.join(PHOTOS, n)) as im:
                w, h = im.size
                ex = im.getexif()
                if ex.get(274) in (5, 6, 7, 8):          # EXIF orientation: rotated 90 deg
                    w, h = h, w
                portrait = h > w
                d = ex.get_ifd(0x8769).get(36867) or ex.get(306)
                date = str(d).strip() if d else None
        except Exception:
            pass
        if not date:
            date = time.strftime("%Y:%m:%d %H:%M:%S", time.localtime(mt))
        with _index_lock:
            _index[n] = [mt, date, portrait]
        changed += 1
        if changed % 200 == 0:
            _save_index()
    if changed:
        _save_index()


def _save_index():
    with _index_lock:
        data = json.dumps(_index)
    tmp = _index_path() + ".tmp"
    with open(tmp, "w") as f:
        f.write(data)
    os.replace(tmp, _index_path())


def _load_index():
    try:
        with open(_index_path()) as f:
            _index.update(json.load(f))
    except Exception:
        pass


def photo_index():
    """All photos as [name, date, portrait]; date/portrait are null until scanned."""
    names = list_photos()
    todo = [n for n in names if n not in _index or
            _index[n][0] != os.path.getmtime(os.path.join(PHOTOS, n))]
    if todo and not _index_busy[0]:
        _index_busy[0] = True
        def run():
            try:
                _scan(todo)
            finally:
                _index_busy[0] = False
        threading.Thread(target=run, daemon=True).start()
    with _index_lock:
        items = [[n] + (_index[n][1:] if n in _index else [None, None]) for n in names]
    return {"ready": not todo, "items": items}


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
        if u.path == "/api/index":
            return self.send(200, json.dumps(photo_index()).encode(), "application/json")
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
    _load_index()
    threading.Thread(target=photo_index, daemon=True).start()
    print(f"Photos: {PHOTOS}\nCache:  {CACHE}\nServing on http://0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
