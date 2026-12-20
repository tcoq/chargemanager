---
description: chargemanager auf den Jetson deployen (Build, Austausch, Healthcheck, Cleanup)
argument-hint: "[--force]"
---

Deploye den aktuellen Stand auf den Jetson.

1. Frag den User: „Jetzt auf den Jetson deployen? Ein laufender Ladevorgang wird kurz unterbrochen.“ – nur bei klarem Ja weiter.
2. Lokal: `git status --short` und `python -m pytest tests` (falls Tests existieren). Uncommittete Änderungen: dem User sagen, dass der letzte Commit deployt wird (`git archive HEAD`), und nachfragen, ob erst `/speichern`.
3. Beauftrage den `deployer`: `bash scripts/jetson/deploy.sh $ARGUMENTS`.
4. Gib den Bericht an den User weiter. Bei Healthcheck-Fehler wurde automatisch zurückgerollt – sag das deutlich.
