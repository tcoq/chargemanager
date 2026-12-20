# Analyse: Umstellung chargemanager auf agentische Entwicklung

Stand: 2026-12-20 · Referenz: `MyApp/.claude/` (PO + architect/developer/tester, Slash-Commands, `docs/tech_stack.md`)

## 1. Ausgangslage

| Thema | Befund |
|---|---|
| Stack | Python 3.11, Flask 2.2, pymodbus 3.15, paho-mqtt, SQLite, Docker (2-Stage, `python:3.11-slim`) – **bleibt unverändert** |
| Umfang | ~3.200 Zeilen, 5 Threads (`main.py`): solaredge, wallboxmanager, chargemanager, smartplug, frontend |
| Wallboxen | `src/wallbox/` mit sauberer Basisklasse `WallboxBase` (NRGkick, Pulsar, KEBA) – gutes Erweiterungsmuster |
| Tests | `tests/*.py` sind **manuelle Hardware-Skripte** mit festen IPs, keine automatisierten Tests |
| Qualität | `pylint_errors.txt` im Repo (UTF-16, teils Windows-Pfade, import-errors weil Abhängigkeiten lokal fehlen) |
| Config | `src/chargemanager.properties` (gitignored), Daten/DB/Logs in `/data` (Volume) |
| Deployment | manuell: Files kopieren → `docker build -t chargemanagerimage .` → `docker run --network=host -v …/data:/data` → Neustart. Kein `--restart`, kein Container-Name, kein Cleanup |
| Git | 179 Commits, Tag `v1.0-backup` (Vortag), neu: Tag `start` (beide auf `3f46dcc`) |
| Jetson | `<jetson-ip>`, Pfad laut `scripts/chargeController.sh`: `<REMOTE_DIR>` |

## 2. Wichtigster Unterschied zu MyApp: echte Hardware

MyApp ist eine Lern-App ohne Nebenwirkungen. chargemanager steuert **Ladestrom, Hausbatterie-Entnahme und Schaltsteckdosen**. Deshalb gelten andere Leitplanken:

1. **Agenten dürfen nie gegen echte Geräte schreiben.** Die Skripte in `tests/` sprechen die echte Wallbox/den Wechselrichter an → sie wandern nach `tests/manual/` und sind für Agenten tabu (per `deny` in den Settings).
2. **Automatisierte Tests brauchen Fakes.** `WallboxBase` ist dafür ideal: eine `FakeWallbox`, ein gemockter Modbus-Client, Unit-Tests für die Lade-Logik in `chargemanager.py` / `chargemanagercommon.py`.
3. **Deployment ist ein Eingriff in ein Live-System** (laufender Ladevorgang wird unterbrochen). Nur auf ausdrücklichen Befehl des Users, nie automatisch.
4. **Keine Geheimnisse/IPs in Agenten-Dateien**; `*.properties` und `data/` werden nie überschrieben oder gelesen.

## 3. Zielbild

```
.claude/
  settings.json        deny: git push/tag -d/-f, Read(data/**), Read(*.properties), ssh außer Jetson
  agents/
    architect.md       Plant Features (Wallbox-Typ, neue Strategie), schreibt docs/architektur.md   [haiku → sonnet bei Lade-Logik]
    developer.md       Setzt Story um in src/ + tests/                                              [sonnet]
    tester.md          pytest + pylint + Review gegen Definition of Done, read-only                 [haiku]
    deployer.md        Ruft nur die Skripte in scripts/jetson/ auf, berichtet Ergebnis              [haiku]
  commands/
    deploy.md          /deploy      → Check → Build → Austausch → Healthcheck → Cleanup
    jetson-status.md   /jetson-status → Container, Disk, Images, Log-Tail
    jetson-cleanup.md  /jetson-cleanup → Prune (mit Vorschau)
    rollback.md        /rollback    → vorheriges Image starten
    speichern.md       /speichern   → Commit (wie MyApp)
    neustart.md        /neustart    → zurück auf Tag `start` (wie MyApp, mit Backup-Branch)
docs/
  tech_stack.md        verbindliche Regeln (siehe 4.)
  requirements.md      User Stories mit „Fertig, wenn“
  architektur.md       Plan der aktuellen Story
  jetson.md            Deploy-Konzept, Befehle, Cleanup-Regeln
CLAUDE.md              PO-Rolle, Ablauf, Guardrails, Hardware-Regeln
scripts/jetson/
  deploy.sh  status.sh  cleanup.sh  rollback.sh
requirements-dev.txt   pytest, pylint (nur lokal, nicht im Image)
```

Die Logik für Deployment liegt in **deterministischen Shell-Skripten**, nicht in Agenten-Prompts. Der Agent/Command ruft sie nur auf und wertet das Ergebnis aus – das ist reproduzierbar, billig (Haiku reicht) und auch ohne Claude von Hand nutzbar.

## 4. `docs/tech_stack.md` (Inhalt, Stack bleibt)

- Python 3.11, Flask, pymodbus, paho-mqtt, SQLite, Docker `--network=host`. **Keine neuen Frameworks** (kein FastAPI, kein ORM, kein asyncio-Umbau) ohne Zustimmung.
- Neue Pakete nur mit Rücksprache; Pinning in `requirements.txt` beibehalten.
- Neue Wallbox = neue Klasse in `src/wallbox/` von `WallboxBase`; keine Sonderfälle in `chargemanager.py`.
- Clean-Code: Funktionen ≤ ~40 Zeilen, keine neuen globalen Zustände, Logging statt `print`, Timeouts bei jedem Netzwerk-/Modbus-Zugriff, Fehler dürfen den Thread nicht beenden.
- Definition of Done: Story-Kriterien erfüllt · pytest grün · pylint ohne neue Errors · Tester ✅ · bei Änderung an Lade-Logik: Sicherheitsnetz (Max-Strom, Phasen, SOC-Grenzen) durch Test abgedeckt.
- Token-Regeln wie in MyApp (nur lesen, was nötig; eine Story nach der anderen; max. 2 Developer↔Tester-Runden).

## 5. Umstellungsplan (Phasen)

| Phase | Inhalt | Aufwand |
|---|---|---|
| 0 ✅ | Tag `start` (und vorhandenes `v1.0-backup`) | erledigt |
| 1 | `CLAUDE.md`, `docs/`, `.claude/settings.json`, Agenten + `/speichern` `/neustart` aus MyApp übernehmen und anpassen | klein |
| 2 | Testfundament: `tests/` → `tests/manual/`, `requirements-dev.txt`, pytest + `FakeWallbox`, erste Tests für Lade-Strategie (slow/fast/tracked), `pylint_errors.txt` entfernen, pylint-Konfiguration | mittel – **Voraussetzung, damit Tester-Agent etwas prüfen kann** |
| 3 | Jetson-Deployment (Abschnitt 6) | mittel |
| 4 | Erste echte Story mit dem Team als Probelauf (z. B. KEBA-Feintuning) | klein |

Reihenfolge-Empfehlung: **1 → 3 → 2**. Deployment bringt dir sofort den größten Zeitgewinn; Tests sind wichtiger für die Qualität langfristig, aber unabhängig davon.

## 6. Jetson-Deployment-Agent

### 6.1 Vorbedingungen (heute nicht erfüllt)

- Auf dem Windows-Rechner existiert **kein `~/.ssh`**, und der Hostkey des Jetson ist nicht bekannt (`Host key verification failed`). Einmalig nötig:
  1. `ssh-keygen -t ed25519` auf dem PC
  2. `ssh-copy-id`-Äquivalent: Public Key in `~/.ssh/authorized_keys` des Jetson
  3. Hostkey **vom User bestätigt** in `known_hosts` aufnehmen (den Fingerprint prüft der User, nicht der Agent)
  4. Passwortlogin für Skripte nicht verwenden; Agenten kennen nie ein Passwort
- SSH-Benutzer: in `config.local.sh` (gitignored).
- `rsync` fehlt unter Windows → Transfer per `git archive HEAD | ssh … tar -x` (nur getrackte Dateien, `data/` und `*.properties` kommen so nie mit).

### 6.2 Ablauf `/deploy`

1. **Preflight (lokal):** Working Tree sauber? Tests grün? Sonst Abbruch bzw. Rückfrage. Commit-Hash ermitteln.
2. **Preflight (Jetson):** Erreichbar? Freier Platz ≥ Schwellwert (z. B. 2 GB)? Läuft aktuell ein Ladevorgang? (Status über Frontend-API `:5000`; bei aktivem Laden den User fragen.)
3. **Transfer:** `git archive` → `<REMOTE_DIR>/` (Zielordner = Build-Kontext).
4. **Build:** `docker build -t chargemanagerimage:<hash> -t chargemanagerimage:latest .` – altes `latest` vorher als `:previous` taggen (Rollback).
5. **Austausch:** Container mit festem Namen `chargemanager`: `docker stop && docker rm`, dann `docker run -d --name chargemanager --restart no --network host -v …/data:/data chargemanagerimage:latest`. 
6. **Healthcheck:** HTTP 200 auf `:5000` + `docker logs --since` ohne Traceback binnen ~30 s. Schlägt er fehl → **automatisches Rollback** auf `:previous`, Meldung an den User.
7. **Cleanup** (automatisch, nur Sicherheitsstufe 1, siehe 6.3).
8. **Bericht:** Hash, Dauer, Image-Größe, Healthcheck, freigegebener Platz.

### 6.3 Aufräumen auf dem Jetson (`/jetson-cleanup`, läuft auch am Ende von `/deploy`)

| Stufe | Aktion | Wann |
|---|---|---|
| 1 – automatisch | `docker image prune -f` (dangling), `docker builder prune -f --filter until=24h`, gestoppte Container außer `chargemanager` entfernen, alte `chargemanagerimage:<hash>` bis auf die letzten 2 | bei jedem Deploy |
| 2 – nach Vorschau + Bestätigung | `docker system prune` (ohne Volumes), `journalctl --vacuum-size=100M`, `apt clean`, alte Logs | `/jetson-cleanup` |
| 3 – nie automatisch | Volumes, `/data`, SQLite-DB, `.properties`, Kernel/`apt autoremove` | nur manuell |

Plus: Warnung, wenn `/` > 80 % voll ist (Nano-SD-Karten sind knapp).

### 6.4 Berechtigungen

In `.claude/settings.json` nur erlaubt: `Bash(ssh <user>@<jetson-ip>:*)`, `Bash(bash scripts/jetson/*)`. Verboten: `git push`, Tags verschieben/löschen, `sudo` über Agent (falls Reboot/`journalctl` nötig → eng begrenzte sudoers-Regel auf dem Jetson, nur für diese Befehle), Zugriff auf `data/`.
`deployer` bekommt `disable-model-invocation`-artiges Verhalten: wird **nur** durch `/deploy` ausgelöst, nie spontan vom PO-Agenten.

### 6.5 Jetson-spezifische Risiken

- Der Nano läuft meist mit altem L4T/Ubuntu 18.04 und älterem Docker: `python:3.11-slim` (arm64) funktioniert, aber BuildKit-Features (`--mount`, `--filter` bei `builder prune`) sind eventuell nicht verfügbar → Skript erkennt die Docker-Version und fällt zurück.
- Build auf dem Nano ist langsam (pip kompiliert evtl. Wheels). Abhilfe später: Cross-Build mit `buildx` auf dem PC und `docker save | ssh docker load` – erst nötig, wenn Build > ~5 min dauert.
- `weekly-reboot.sh` killt `python3` per `pkill -f` – mit Container-Betrieb unnötig bzw. irreführend; prüfen, ob der Cron-Eintrag noch sinnvoll ist.

## 7. Risiken & Gegenmaßnahmen

| Risiko | Maßnahme |
|---|---|
| Agent ändert Lade-Logik und bricht Sicherheitsgrenzen | Tests für Max-Strom/Phasen/SOC vor Freigabe; Architect für alles in `chargemanager*.py` |
| Deploy unterbricht laufende Ladung | Preflight prüft Ladestatus, Rückfrage |
| Fehlerhafter Build tötet den laufenden Dienst | altes Image bleibt als `:previous`, automatisches Rollback |
| SD-Karte läuft voll | Cleanup bei jedem Deploy + Warnschwelle |
| Kontingent | wie MyApp: eine Story, kurze Aufträge, Haiku für Tester/Deployer, `maxTurns` |

## 8. Offene Entscheidungen

1. SSH-Key-Setup (User/IP stehen in `config.local.sh`) – durch dich ausführen/bestätigen.
2. Soll `v1.0-backup` bleiben (identisch mit `start`)? Vorschlag: ja, schadet nicht.
3. Reihenfolge: erst Deployment (Empfehlung) oder erst Testfundament?
4. Darf `/deploy` einen laufenden Ladevorgang unterbrechen, oder immer abbrechen und warten?
