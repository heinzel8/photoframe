# photoframe

Minimal photo frame: Python server that resizes photos to the client screen, plus a slideshow page for old Android tablets (Chrome 101 / Android 6).

- `python3 server.py` serves on port 8080
- Put photos in `photos/`, resized copies go to `cache/`
- `set-ap-pw.sh` sets the Wi-Fi password of the Shelly access point used by the tablet
