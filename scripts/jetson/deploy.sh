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
check_ssh
FREE=$(rsh "df -Pm / | awk 'NR==2{print \$4}'")
[ "${FREE:-0}" -lt "$MIN_FREE_MB" ] && info "WARNUNG: nur $FREE MB frei (< $MIN_FREE_MB MB) – Cleanup läuft nach dem Build; bei Build-Fehler erst /jetson-cleanup."
rsh 'docker --version' || die "Docker auf dem Jetson nicht verfügbar (Gruppe 'docker'?)"

STATUS=$(curl -s -m 25 "http://$JETSON_HOST:$WEB_PORT/api/status" 2>/dev/null || true)
if echo "$STATUS" | grep -q '"charging": *true'; then
  [ "$FORCE" -eq 1 ] || die "LADEVORGANG AKTIV – Deploy abgebrochen (mit --force trotzdem, nur nach Rückfrage beim User)." 3
  info "Ladevorgang aktiv, --force gesetzt."
elif ! echo "$STATUS" | grep -q '"charging"'; then
  info "HINWEIS: Ladestatus unbekannt (/api/status liefert kein 'charging' bzw. 403 wegen Secret, siehe US-2)."
fi

info "Übertrage Commit $HASH..."
rsh "rm -rf $REMOTE_DIR/build_ctx && mkdir -p $REMOTE_DIR/build_ctx" || die "Zielverzeichnis nicht anlegbar"
# core.autocrlf=false: git archive darf unter Windows keine CRLF erzeugen (sonst: "exec ./run.sh: no such file or directory")
git -c core.autocrlf=false -c core.eol=lf archive HEAD dockerfile requirements.txt src templates static | rsh "tar -x -C $REMOTE_DIR/build_ctx" || die "Transfer fehlgeschlagen"
[ "$(rsh "grep -c \$'\\r' $REMOTE_DIR/build_ctx/src/run.sh")" = "0" ] || die "run.sh enthält CRLF-Zeilenenden - Abbruch vor dem Build." 8

info "Build (kann auf dem Nano einige Minuten dauern)..."
rsh "docker image inspect $IMAGE:latest >/dev/null 2>&1 && docker tag $IMAGE:latest $IMAGE:previous; true"
# Why: DOCKER_BUILDKIT=1 uses the newer builder (the Legacy-Builder is deprecated) and caches layers better.
rsh "cd $REMOTE_DIR/build_ctx && DOCKER_BUILDKIT=1 docker build -f dockerfile -t $IMAGE:$HASH -t $IMAGE:latest ." || {
  rsh "docker image inspect $IMAGE:previous >/dev/null 2>&1 && docker tag $IMAGE:previous $IMAGE:latest; true"
  die "Build fehlgeschlagen – laufender Container wurde nicht angefasst." 4; }

info "Tausche Container aus..."
# Alte, unbenannte Container aus dem manuellen Betrieb ebenfalls stoppen.
rsh "ids=\$(docker ps -q --filter ancestor=$IMAGE:previous); [ -n \"\$ids\" ] && docker stop -t 10 \$ids >/dev/null && docker rm \$ids >/dev/null; true"
stop_container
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
