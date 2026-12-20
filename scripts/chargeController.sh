#!/bin/bash
# Wird per Root-Cron (@reboot, sleep 30) aufgerufen. Muss idempotent sein: nie einen zweiten Container starten.
# Normalfall: Container "chargemanager" existiert (von /deploy angelegt, bewusst --restart no, damit der Start erst nach dem sleep 30 des Crons erfolgt).
echo "Starting chargecontroller docker..."
if docker inspect chargemanager >/dev/null 2>&1; then
    docker start chargemanager
else
    # Fallback (z. B. nach manuellem Löschen): gleicher Container wie bei /deploy
    docker run -d --name chargemanager --restart no --network host \
        --volume /home/steffen/my-scripts/chargemanager/data:/data chargemanagerimage:latest
fi
echo "Chargecontroller docker running..."
