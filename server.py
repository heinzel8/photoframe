#!/usr/bin/env python3
"""Minimal photo frame server: serves a slideshow page and resized images."""
import json, os, random, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from PIL import Image, ImageOps

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.expanduser(os.environ.get("PHOTOFRAME_DATA", "~/photoframe"))
PHOTOS = os.environ.get("PHOTOFRAME_PHOTOS", os.path.join(DATA, "photos"))
CACHE = os.environ.get("PHOTOFRAME_CACHE", os.path.join(DATA, "cache"))
PORT = int(os.environ.get("PORT", "8080"))
EXTS = (".jpg", ".jpeg", ".png", ".webp")
lock = threading.Lock()


def list_photos():
    return sorted(f for f in os.listdir(PHOTOS) if f.lower().endswith(EXTS))


def resized(name, w, h):
    src = os.path.join(PHOTOS, name)
    out = os.path.join(CACHE, f"{os.path.splitext(name)[0]}_{w}x{h}.jpg")
    with lock:
        if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((w, h), Image.LANCZOS)
                im.save(out, "JPEG", quality=85, optimize=True, progressive=True)
    return out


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
        if u.path.startswith("/img/"):
            name = os.path.basename(unquote(u.path[5:]))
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
    os.makedirs(CACHE, exist_ok=True)
    print(f"Serving on http://0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
