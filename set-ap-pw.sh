#!/usr/bin/env bash
# Set Shelly AP password interactively. Usage: set-ap-pw.sh [ip] [ssid]
IP=${1:-192.168.188.103}
SSID=${2:-PhotoFrame}
read -r -s -p "Password for '$SSID' on $IP (Enter = use clipboard): " PW; echo
if [ -z "$PW" ]; then
  PW=$(wl-paste --no-newline 2>/dev/null)
  echo "Using clipboard (${#PW} chars)."
else
  read -r -s -p "Repeat: " PW2; echo
  [ "$PW" = "$PW2" ] || { echo "Passwords do not match"; exit 1; }
  unset PW2
fi
if [ ${#PW} -lt 8 ] || [ ${#PW} -gt 63 ]; then
  echo "Password must be 8-63 chars (got ${#PW})"; exit 1
fi
BODY=$(python3 -c 'import json,sys;print(json.dumps({"config":{"ap":{"ssid":sys.argv[1],"pass":sys.argv[2],"is_open":False,"enable":True,"range_extender":{"enable":True}}}}))' "$SSID" "$PW")
curl -s -X POST "http://$IP/rpc/WiFi.SetConfig" -d "$BODY"; echo
unset PW BODY
echo "Done. SSID '$SSID' on $IP now uses the new password."
