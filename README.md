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

## Controls (touch first)

- Tap: show/hide controls (buttons at the top, info line at the bottom)
- Tap left/right edge (15 % of width, full height): previous/next photo
- Swipe left/right: next/previous photo
- Pinch or double tap: zoom (also in full screen); drag to pan. Slideshow pauses while zoomed
- Info line: one line with counter, date/time, place
- Details: movable window (drag its title bar) with file, size, camera, GPS
- Map: maximize/restore and close buttons; resize with the handle at its top-left corner
- Mouse/keys: wheel and double click zoom, left/right, space (pause), `i` (controls), `m` (map),
  `d` (details), `s` (settings), `f` (full screen), Esc (reset zoom)

## Settings

Saved per device (browser localStorage):

- Slideshow: time per photo, transition (fade, slide, none) and its time, order (shuffled, by name, by date)
- Portrait photos: show, pair two side by side, or skip
- Filters: folders (with subfolders), date (all, on this day +/- N days, range)
- Date format and seconds; clock overlay (corner, size, date)
- Info line text size and background; map zoom level and size (S/M/L or custom by dragging)
- Always visible when controls are hidden: info line, controls, map, details

The server builds a photo index (date taken, portrait) in the background and caches it in
`cache/index-v1.json`. Date filters and portrait handling use it once it is ready.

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

1. Copy `unraid/my-photoframe.xml` to `/boot/config/plugins/dockerMan/templates-user/`.
2. Docker tab > Add Container > Template `photoframe` > Apply.
   Image: `ghcr.io/heinzel8/photoframe:latest`. The container is managed by Unraid.
3. Automatic updates: plugin "Auto Update Applications" (Community Applications),
   Settings > Auto Update Applications > Docker: enable for `photoframe`.

## Release

```sh
git tag v1.2.3 && git push origin v1.2.3
```

GitHub Actions (`.github/workflows/docker.yml`) builds the image and pushes
`ghcr.io/heinzel8/photoframe:1.2.3` and `:latest`. Unraid shows "update ready" and the
auto-update plugin installs it on its next run.

## Other files

- `set-ap-pw.sh` sets the Wi-Fi password of the Shelly access point used by the tablet.
