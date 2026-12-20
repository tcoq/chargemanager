#!/usr/bin/env bash
# Aufräumen auf dem Jetson. Volumes, /data, DB und .properties werden NIE angefasst.
#   (ohne Argument)  Vorschau, löscht nichts
#   --auto           Stufe 1 (still): ungenutzte Container/Images, Build-Cache, alte Hash-Images
#   --apply          Stufe 1 + 2: zusätzlich docker system prune (ohne Volumes), Journal, apt-Cache, Build-Kontext
set -uo pipefail
cd "$(dirname "$0")/../.."
source scripts/jetson/config.sh
MODE="${1:-preview}"
check_ssh

old_hash_images() {  # alle Hash-Tags außer latest/previous/deps und außer den letzten $KEEP_HASH_IMAGES
  rsh "docker images --format '{{.Tag}}' $IMAGE | grep -vE '^(latest|previous|deps|<none>)\$' | tail -n +$((KEEP_HASH_IMAGES+1))"
}

if [ "$MODE" = preview ]; then
  echo "== Vorschau (nichts wird gelöscht)"
  rsh "df -h / | tail -1; docker system df 2>/dev/null"
  echo "-- gestoppte Container (außer $CONTAINER):"; rsh "docker ps -a --filter status=exited --format '{{.Names}} ({{.Image}})'"
  echo "-- Images ohne Tag (dangling):";           rsh "docker images -f dangling=true --format '{{.ID}} {{.Size}}'"
  echo "-- alte $IMAGE-Hash-Tags:";                old_hash_images
  echo "-- Journal:";   rsh "journalctl --disk-usage 2>/dev/null || echo 'nicht lesbar'"
  echo "-- apt-Cache:"; rsh "du -sh /var/cache/apt 2>/dev/null"
  echo "-- Build-Kontext:"; rsh "du -sh $REMOTE_DIR/build_ctx 2>/dev/null"
  echo "Ausführen mit: bash scripts/jetson/cleanup.sh --apply"
  exit 0
fi

BEFORE=$(rsh "df -Pm / | awk 'NR==2{print \$4}'")
# Stufe 1
# Note: the tag :deps (builder stage, see deploy.sh) is tagged, so image prune keeps it and with it the pip-install layers.
rsh "docker container prune -f >/dev/null 2>&1; docker image prune -f >/dev/null 2>&1; docker builder prune -f >/dev/null 2>&1; true"
for t in $(old_hash_images); do rsh "docker rmi $IMAGE:$t >/dev/null 2>&1; true"; done
# Stufe 2
if [ "$MODE" = "--apply" ]; then
  rsh "docker system prune -f >/dev/null 2>&1; true"          # ohne --volumes!
  rsh "sudo -n journalctl --vacuum-size=100M >/dev/null 2>&1 || echo 'Journal: kein sudo -n, übersprungen'"
  rsh "sudo -n apt-get clean >/dev/null 2>&1 || echo 'apt: kein sudo -n, übersprungen'"
  rsh "rm -rf $REMOTE_DIR/build_ctx"
fi
AFTER=$(rsh "df -Pm / | awk 'NR==2{print \$4}'")
USED=$(rsh "df -P / | awk 'NR==2{gsub(\"%\",\"\",\$5); print \$5}'")
info "Cleanup ($MODE): $(( AFTER - BEFORE )) MB freigegeben, jetzt $AFTER MB frei ($USED % belegt)."
[ "${USED:-0}" -ge 80 ] && info "WARNUNG: Datenträger > 80 % voll – /jetson-cleanup (Stufe 2) ausführen."
exit 0
