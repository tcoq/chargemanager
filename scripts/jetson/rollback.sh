#!/usr/bin/env bash
# Startet das vorherige Image (chargemanagerimage:previous). Aufruf: bash scripts/jetson/rollback.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
source scripts/jetson/config.sh
check_ssh
rsh "docker image inspect $IMAGE:previous >/dev/null 2>&1" || die "Kein :previous-Image vorhanden." 6
stop_container
rsh "docker tag $IMAGE:previous $IMAGE:latest"
start_container previous || die "Start fehlgeschlagen" 5
healthcheck && info "Rollback OK" || die "Rollback gestartet, Healthcheck fehlgeschlagen – manuell prüfen!" 7
