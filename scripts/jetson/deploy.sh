#!/usr/bin/env bash
# Deployt den letzten Commit (git archive HEAD) auf den Jetson: Build, Austausch, Healthcheck, Rollback bei Fehler, Cleanup.
# Aufruf: bash scripts/jetson/deploy.sh [--force]   (--force: auch bei aktivem Ladevorgang)
set -uo pipefail
cd "$(dirname "$0")/../.."
source scripts/jetson/config.sh
FORCE=0; [ "${1:-}" = "--force" ] && FORCE=1
START=$(date +%s)
# Why: every step is prefixed with the seconds since start, so the next slow deploy shows which step takes the time.
info() { echo "[jetson +$(( $(date +%s) - START ))s] $*"; }

HASH=$(git rev-parse --short HEAD)
DIRTY=$(git status --short | grep -v '^??' | wc -l)
[ "$DIRTY" -gt 0 ] && info "HINWEIS: $DIRTY uncommittete Änderung(en) – deployt wird nur Commit $HASH."

info "Preflight..."
# Why one ssh call: every ssh connection costs a full handshake (no ControlMaster on Windows OpenSSH).
# Output lines: 1 = "ok" (ssh works), 2 = free MB, 3 = docker version or NODOCKER.
PRE=$(rsh "echo ok; df -Pm / | awk 'NR==2{print \$4}'; docker --version 2>/dev/null || echo NODOCKER" 2>/dev/null)
[ "$(echo "$PRE" | sed -n 1p)" = "ok" ] || die "SSH zu $JETSON nicht möglich (Key/Hostkey/Netz). Siehe docs/jetson.md, Abschnitt SSH-Einrichtung." 2
FREE=$(echo "$PRE" | sed -n 2p)
[ "${FREE:-0}" -lt "$MIN_FREE_MB" ] && info "WARNUNG: nur $FREE MB frei (< $MIN_FREE_MB MB) – Cleanup läuft nach dem Build; bei Build-Fehler erst /jetson-cleanup."
PRE_DOCKER=$(echo "$PRE" | sed -n 3p)
[ -n "$PRE_DOCKER" ] && [ "$PRE_DOCKER" != "NODOCKER" ] || die "Docker auf dem Jetson nicht verfügbar (Gruppe 'docker'?)"
echo "$PRE_DOCKER"

# Why in the background: the status request can take ~10-25 s; it runs during transfer/build and is evaluated
# BEFORE anything is stopped (see "Ladestatus auswerten" below), so the safety check is unchanged, just not serial.
STATUS_FILE=$(mktemp)
curl -s -m 25 "http://$JETSON_HOST:$WEB_PORT/api/status" >"$STATUS_FILE" 2>/dev/null &
STATUS_PID=$!
trap 'kill "$STATUS_PID" 2>/dev/null; rm -f "$STATUS_FILE"' EXIT

info "Übertrage Commit $HASH..."
rsh "rm -rf $REMOTE_DIR/build_ctx && mkdir -p $REMOTE_DIR/build_ctx" || die "Zielverzeichnis nicht anlegbar"
# core.autocrlf=false: git archive darf unter Windows keine CRLF erzeugen (sonst: "exec ./run.sh: no such file or directory")
git -c core.autocrlf=false -c core.eol=lf archive HEAD dockerfile requirements.txt src templates static | rsh "tar -x -C $REMOTE_DIR/build_ctx" || die "Transfer fehlgeschlagen"
[ "$(rsh "grep -c \$'\\r' $REMOTE_DIR/build_ctx/src/run.sh")" = "0" ] || die "run.sh enthält CRLF-Zeilenenden - Abbruch vor dem Build." 8

info "Build (kann auf dem Nano einige Minuten dauern)..."
rsh "docker image inspect $IMAGE:latest >/dev/null 2>&1 && docker tag $IMAGE:latest $IMAGE:previous; true"
# Why: no BuildKit here - the Nano's Docker 24 has no buildx plugin, so DOCKER_BUILDKIT=1 aborts the build.
# Why a separate :deps build: cleanup.sh runs "docker image prune" after every deploy and would delete the untagged
# builder stage (pip install) each time. The tagged :deps image keeps those layers, so pip install is cached.
# --cache-from points the classic builder (no BuildKit) at it explicitly.
rsh "cd $REMOTE_DIR/build_ctx && docker build --target builder -f dockerfile -t $IMAGE:deps . && docker build --cache-from $IMAGE:deps -f dockerfile -t $IMAGE:$HASH -t $IMAGE:latest ." || {
  rsh "docker image inspect $IMAGE:previous >/dev/null 2>&1 && docker tag $IMAGE:previous $IMAGE:latest; true"
  die "Build fehlgeschlagen – laufender Container wurde nicht angefasst." 4; }

# Ladestatus auswerten: wait for the background request; nothing has been stopped yet, so aborting here is safe.
wait "$STATUS_PID" 2>/dev/null
STATUS=$(cat "$STATUS_FILE")
if echo "$STATUS" | grep -q '"charging": *true'; then
  if [ "$FORCE" -ne 1 ]; then
    # Why: the build already moved :latest to the new image; restore it so :previous keeps meaning "the running image" on the next deploy.
    rsh "docker image inspect $IMAGE:previous >/dev/null 2>&1 && docker tag $IMAGE:previous $IMAGE:latest; true"
    die "LADEVORGANG AKTIV – Deploy abgebrochen (mit --force trotzdem, nur nach Rückfrage beim User)." 3
  fi
  info "Ladevorgang aktiv, --force gesetzt."
elif ! echo "$STATUS" | grep -q '"charging"'; then
  info "HINWEIS: Ladestatus unbekannt (/api/status liefert kein 'charging' bzw. 403 wegen Secret, siehe US-2)."
fi

info "Tausche Container aus..."
# Alte, unbenannte Container aus dem manuellen Betrieb ebenfalls stoppen (im selben ssh-Aufruf wie der Stop des benannten Containers).
stop_container "ids=\$(docker ps -q --filter ancestor=$IMAGE:previous); [ -n \"\$ids\" ] && docker stop -t 8 \$ids >/dev/null && docker rm \$ids >/dev/null; "
start_container latest || die "Container-Start fehlgeschlagen" 5

if healthcheck; then
  RESULT=OK
else
  info "Healthcheck FEHLGESCHLAGEN – sichere Diagnose, dann Rollback auf :previous"
  echo "---- Diagnose (neuer Container) ----"
  rsh "docker inspect -f 'Running={{.State.Running}} ExitCode={{.State.ExitCode}} OOMKilled={{.State.OOMKilled}} Error={{.State.Error}} Started={{.State.StartedAt}} Finished={{.State.FinishedAt}}' $CONTAINER 2>&1"
  echo "-- docker logs (letzte 40 Zeilen)"; rsh "docker logs --tail 40 $CONTAINER 2>&1"
  echo "-- data/logs.log (letzte 25 Zeilen)"; rsh "tail -n 25 $REMOTE_DIR/data/logs.log 2>&1"
  echo "-- HTTP vom PC: $(http_code)"
  echo "------------------------------------"
  stop_container
  if rsh "docker image inspect $IMAGE:previous >/dev/null 2>&1"; then
    rsh "docker tag $IMAGE:previous $IMAGE:latest"; start_container previous
    healthcheck && RESULT="ROLLBACK (altes Image läuft wieder)" || RESULT="ROLLBACK FEHLGESCHLAGEN – Dienst steht, manuell prüfen!"
  else
    RESULT="FEHLER – kein previous-Image vorhanden, Dienst steht!"
  fi
fi

info "Cleanup (Stufe 1)..."
bash scripts/jetson/cleanup.sh --auto || true

echo "------------------------------------------------"
echo "Ergebnis : $RESULT"
echo "Commit   : $HASH"
echo "Dauer    : $(( $(date +%s) - START )) s"
echo "Image    : $(rsh "docker images --format '{{.Size}}' $IMAGE:latest")"
echo "Frei     : $(rsh "df -Ph / | awk 'NR==2{print \$4\" (\"\$5\" belegt)\"}'")"
[ "$RESULT" = OK ]
