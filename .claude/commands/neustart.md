---
description: Alles zurück auf den Git-Tag `start` (Stand wird vorher in einem Backup-Branch gesichert)
---
1. Frag den User ausdrücklich, ob wirklich alles auf Tag `start` zurückgesetzt werden soll (Arbeit wird vorher gesichert). Nur bei klarem Ja weiter.
2. Sichern: `git checkout -b backup/<JJJJ-MM-TT-HHMM>`, `git add -A`, `git commit -m "Backup vor Neustart"` (nur bei Änderungen).
3. Zurück: `git checkout main`, `git reset --hard start`. `git clean -fd` nur nach Anzeige von `git clean -nd` und Bestätigung; `data/` und `*.properties` bleiben immer unberührt.
4. Bericht: Backup-Branch nennen. Tags `start` und `v1.0-backup` nie verschieben oder löschen.
