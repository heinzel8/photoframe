# photoframe

Minimal photo frame: Python server that resizes photos to the client screen, plus a slideshow page for old Android tablets (Chrome 101 / Android 6).

- `python3 server.py` serves on port 8080
- Photos are read from `~/photoframe/photos`, resized copies go to `~/photoframe/cache`
  (override with `PHOTOFRAME_DATA`, `PHOTOFRAME_PHOTOS`, `PHOTOFRAME_CACHE`)
- `set-ap-pw.sh` sets the Wi-Fi password of the Shelly access point used by the tablet
