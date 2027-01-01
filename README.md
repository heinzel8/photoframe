# photoframe

Minimal photo frame: Python server that resizes photos to the client screen, plus a slideshow page for old Android tablets (Chrome 101 / Android 6).

## Run locally

```sh
python3 server.py
```

Open `http://<host>:8080/`.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `PHOTOFRAME_DATA` | `~/photoframe` | Base folder for `photos/` and `cache/` |
| `PHOTOFRAME_PHOTOS` | `$PHOTOFRAME_DATA/photos` | Source photos (read-only is fine) |
| `PHOTOFRAME_CACHE` | `$PHOTOFRAME_DATA/cache` | Resized JPEGs (must be writable) |
| `PHOTOFRAME_PORT` | `8080` | HTTP port |
| `PHOTOFRAME_RECURSIVE` | `1` | Include subfolders (`0` = top level only) |
| `PHOTOFRAME_GEO` | `1` | Place names (OSM Overpass) and map tiles (OSM), proxied and cached in `cache/` |
| `PHOTOFRAME_LANG` | `de` | Language for place names |
| `PHOTOFRAME_PEAK_KM` | `0.4` | Show a summit name when the photo is within this distance |
| `PHOTOFRAME_OVERPASS` | `https://overpass-api.de/api/interpreter` | Overpass API endpoint |

Place names: summit within 0.4 km, else the village/town/city you are in, else "close to <nearest town>".

## Controls

- Tap: show/hide controls (prev/next, full screen, map, pause, photo info)
- Tap left/right edge (15 % of width, full height): previous/next photo
- Swipe left/right (touch): next/previous photo
- Map: resize with the handle at its top-left corner
- Keys: left/right, space (pause), `i` (info), `m` (map), `f` (full screen)

Map data: (c) OpenStreetMap contributors.

## Docker

```sh
docker build -t photoframe .
docker run -d --name photoframe -p 8080:8080 \
  -v /path/to/photos:/photos:ro \
  -v /path/to/cache:/cache \
  photoframe
```

The container runs as `99:100` (Unraid `nobody:users`).

## Unraid

1. Copy the repo to e.g. `/mnt/user/appdata/photoframe/src` and build:
   `docker build -t photoframe /mnt/user/appdata/photoframe/src`
2. Docker tab > Add Container:
   - Repository: `photoframe`
   - Port: container `8080` -> host `8080`
   - Path: container `/photos` -> host share, access `Read Only`
   - Path: container `/cache` -> `/mnt/user/appdata/photoframe/cache`
3. Or use `docker-compose.yml` with the Compose Manager plugin.

## Other files

- `set-ap-pw.sh` sets the Wi-Fi password of the Shelly access point used by the tablet.
