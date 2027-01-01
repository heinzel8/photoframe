#!/usr/bin/env python3
"""Minimal photo frame server: serves a slideshow page and resized images."""
import json, os, random, signal, sys, threading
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


def meta(name):
    """Date taken, size and camera for one photo (cached by mtime)."""
    src = os.path.join(PHOTOS, name)
    st = os.stat(src)
    hit = _meta.get(name)
    if hit and hit[0] == st.st_mtime:
        return hit[1]
    info = {"name": name, "bytes": st.st_size, "date": None, "camera": None,
            "width": None, "height": None}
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
    except Exception:
        pass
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
