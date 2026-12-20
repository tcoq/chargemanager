#!/usr/bin/env bash
# Gemeinsame Konfiguration und Helfer für die Jetson-Skripte (wird von den anderen Skripten "gesourced").
# Private Werte (IP, Benutzer, Pfad) stehen in config.local.sh (gitignored). Vorlage: config.local.sh.example
LOCAL_CFG="$(dirname "${BASH_SOURCE[0]}")/config.local.sh"
[ -f "$LOCAL_CFG" ] && source "$LOCAL_CFG"
: "${JETSON_USER:?JETSON_USER fehlt - config.local.sh anlegen (siehe config.local.sh.example)}"
: "${JETSON_HOST:?JETSON_HOST fehlt - config.local.sh anlegen}"
: "${REMOTE_DIR:?REMOTE_DIR fehlt - config.local.sh anlegen}"   # enthaelt data/ (Volume) - wird nie geloescht
CONTAINER="chargemanager"
IMAGE="chargemanagerimage"
WEB_PORT="${WEB_PORT:-5000}"
MIN_FREE_MB="${MIN_FREE_MB:-1500}"
KEEP_HASH_IMAGES=2

JETSON="$JETSON_USER@$JETSON_HOST"
# BatchMode: nie nach Passwort fragen; Hostkey muss bereits in known_hosts stehen (kein automatisches Akzeptieren).
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=8 -o ServerAliveInterval=10 -o LogLevel=ERROR)

rsh() { ssh "${SSH_OPTS[@]}" "$JETSON" "$@"; }
info() { echo "[jetson] $*"; }
die()  { echo "[jetson] FEHLER: $*" >&2; exit "${2:-1}"; }

check_ssh() {
  rsh 'echo ok' >/dev/null 2>&1 || die "SSH zu $JETSON nicht möglich (Key/Hostkey/Netz). Siehe docs/jetson.md, Abschnitt SSH-Einrichtung." 2
}

# Startet den Container (Image-Tag als $1). --restart no ist Absicht: nach dem Boot startet ihn der Root-Cron erst nach "sleep 30" (siehe docs/jetson.md).
start_container() {
  rsh "docker run -d --name $CONTAINER --restart no --network host --volume $REMOTE_DIR/data:/data $IMAGE:$1" >/dev/null
}
# Why -t 8: the app stops fast on SIGTERM, 8 s is enough grace before SIGKILL and saves time on every deploy.
# $1 (optional): shell snippet (must end with ";") that runs in the SAME ssh call before the stop - saves one ssh round trip.
stop_container() {
  rsh "${1:-}docker stop -t 8 $CONTAINER >/dev/null 2>&1; docker rm $CONTAINER >/dev/null 2>&1; true"
}
# HTTP-Statuscode der Weboberfläche, vom PC aus abgefragt (auf dem Jetson ist curl nicht installiert). 000 = keine Antwort.
# Die Weboberfläche braucht oft ~10 s pro Antwort, daher großzügiger Timeout. (curl gibt bei Fehlern selbst 000 aus.)
http_code() { curl -s -o /dev/null -m 25 -w '%{http_code}' "http://$JETSON_HOST:$WEB_PORT/${1:-}" 2>/dev/null; true; }
# Wartet bis zu 40 s auf eine HTTP-Antwort (jeder Statuscode zählt, 403 = Secret aktiv = lebt) und prüft, dass der Container noch läuft.
healthcheck() {
  local i code
  for i in $(seq 1 20); do
    sleep 2
    code=$(http_code)
    if [ "$code" != "000" ] && [ "$(rsh "docker inspect -f '{{.State.Running}}' $CONTAINER 2>/dev/null")" = "true" ]; then
      sleep 5
      [ "$(rsh "docker inspect -f '{{.State.Running}}' $CONTAINER 2>/dev/null")" = "true" ] && { info "Healthcheck OK (HTTP $code)"; return 0; }
    fi
  done
  return 1
}
