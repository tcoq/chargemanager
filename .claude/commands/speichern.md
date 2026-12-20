---
description: Aktuellen Stand der App sichern (Git-Commit)
argument-hint: "[was hast du gemacht?]"
allowed-tools: Bash(git status:*), Bash(git add:*), Bash(git commit:*), Bash(git log:*)
---

Sichere den aktuellen Stand als Git-Commit auf dem aktuellen Branch.

1. `git status --short` – wenn nichts geändert ist, sag dem User, dass schon alles gesichert ist, und hör auf.
2. `git add -A`
3. Commit-Nachricht auf Deutsch, kurz: nimm $ARGUMENTS, falls angegeben, sonst fasse die Änderungen in einem Satz zusammen.
4. Sag dem User: „Gespeichert.“ und in einem Satz, was gesichert wurde.

Nicht pushen. Den Tag `start` nicht anfassen.
