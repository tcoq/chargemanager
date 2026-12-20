---
description: Jetson aufräumen (Docker-Reste, Build-Cache, alte Images, Logs) mit Vorschau
---
1. Beauftrage den `deployer`: `bash scripts/jetson/cleanup.sh` (zeigt nur eine Vorschau, löscht nichts).
2. Zeig dem User, was entfernt würde und wie viel Platz frei wird. Frag, ob ausgeführt werden soll.
3. Bei Ja: `bash scripts/jetson/cleanup.sh --apply`. Volumes und `/data` werden nie angefasst.
