#!/usr/bin/env bash
# Zeigt den Zustand des Jetson. Aufruf: bash scripts/jetson/status.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
source scripts/jetson/config.sh
check_ssh
echo "== Host";       rsh "uptime -p; cat /sys/devices/virtual/thermal/thermal_zone0/temp 2>/dev/null | awk '{printf \"Temp: %.1f C\n\", \$1/1000}'"
echo "== Speicher";   rsh "df -h / | tail -1; free -m | awk 'NR==2{print \"RAM frei: \"\$7\" MB\"}'"
echo "== Container";  rsh "docker ps -a --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}' | head -8; echo \"(gesamt: \$(docker ps -aq | wc -l), laufend: \$(docker ps -q | wc -l))\""
echo "== Images";     rsh "docker images --format 'table {{.Repository}}\t{{.Tag}}\t{{.Size}}\t{{.CreatedSince}}' | head -15"
echo "== Docker";     rsh "docker system df 2>/dev/null"
echo "== HTTP";       echo "Port $WEB_PORT: HTTP $(http_code)"
echo "== Log (letzte 12 Zeilen)"; rsh "tail -n 12 $REMOTE_DIR/data/logs.log 2>/dev/null || docker logs --tail 12 $CONTAINER 2>&1"
