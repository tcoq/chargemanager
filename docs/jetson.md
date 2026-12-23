# Jetson-Deployment

Ziel: `<user>@<jetson-ip>`, Projektordner `<REMOTE_DIR>` (enthält `data/` = Docker-Volume).
Konfiguration der Skripte: `scripts/jetson/config.sh`; private Werte (IP, User, Pfad) in `scripts/jetson/config.local.sh` (gitignored, Vorlage `.example`).

## Commands / Skripte
| Command | Skript | Wirkung |
|---|---|---|
| `/deploy` | `deploy.sh [--force]` | Preflight → `git archive HEAD` → Build → Container tauschen → Healthcheck → Rollback bei Fehler → Cleanup Stufe 1 |
| `/jetson-status` | `status.sh` | Temp, Speicher, Container, Images, HTTP, Log-Tail |
| `/jetson-cleanup` | `cleanup.sh` / `--apply` | Vorschau / Stufe 1+2 |
| `/rollback` | `rollback.sh` | `:previous` starten |

Deployt wird immer der **letzte Commit** (nur `dockerfile`, `requirements.txt`, `src`, `templates`, `static`).
`data/`, `*.properties`, DB und Logs werden nie überschrieben. Container: Name `chargemanager`, `--restart no` (bewusst, siehe „Boot / Cron“), `--network host`.
Der Healthcheck akzeptiert jede HTTP-Antwort auf Port 5000 (auch 403 bei aktivem Secret) und prüft, dass der Container 5 s später noch läuft.

## Cleanup-Stufen
1. automatisch bei jedem Deploy: gestoppte Container, dangling Images, Build-Cache, Hash-Images außer den letzten 2
2. `/jetson-cleanup`: zusätzlich `docker system prune` (ohne Volumes), Journal auf 100 MB, apt-Cache, Build-Kontext
3. nie automatisch: Volumes, `/data`, DB, `.properties`, `apt autoremove`

## SSH-Einrichtung (einmalig, Windows PowerShell)
```powershell
# 1. Schlüssel erzeugen (Passphrase leer lassen = Agent kann ihn nutzen; LAN-only-Key, nur für den Jetson)
New-Item -ItemType Directory -Force $env:USERPROFILE\.ssh | Out-Null
ssh-keygen -t ed25519 -C "chargemanager-deploy" -f $env:USERPROFILE\.ssh\id_ed25519_jetson

# 2. Public Key auf den Jetson kopieren (fragt Hostkey-Fingerprint und einmalig dein Jetson-Passwort)
scp $env:USERPROFILE\.ssh\id_ed25519_jetson.pub <user>@<jetson-ip>:/tmp/jetson.pub
ssh <user>@<jetson-ip> "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat /tmp/jetson.pub >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && rm /tmp/jetson.pub"
```
Den Fingerprint beim ersten Verbinden vergleichst **du** mit dem auf dem Jetson (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`), dann `yes`.

3. Datei `%USERPROFILE%\.ssh\config` anlegen, damit der Schlüssel automatisch benutzt wird:
```
Host <jetson-ip>
    User <user>
    IdentityFile ~/.ssh/id_ed25519_jetson
    IdentitiesOnly yes
```
4. Test (muss ohne Passwort funktionieren): `ssh -o BatchMode=yes <user>@<jetson-ip> "docker ps"`

Falls `docker ps` „permission denied“ meldet: auf dem Jetson `sudo usermod -aG docker <user>` und neu einloggen.
Optional für Cleanup Stufe 2 (`sudo visudo -f /etc/sudoers.d/chargemanager-cleanup`):
```
<user> ALL=(root) NOPASSWD: /bin/journalctl --vacuum-size=100M, /usr/bin/apt-get clean
```

## Boot / Cron (wichtig)
Auf dem Jetson startet ein Root-Cron (`@reboot … sleep 30 && sh <my-scripts>/chargeController.sh`) den Container. Die 30 s Wartezeit sind wichtig
(Netzwerk/Broker müssen bereit sein). Deshalb läuft der Container mit **`--restart no`**: Docker darf ihn nicht selbst beim Boot starten.
`chargeController.sh` ist **idempotent** (`docker start chargemanager`, nie ein zweites `docker run`), damit nie zwei Regler gleichzeitig gegen dieselbe Wallbox laufen.
Die Repo-Version `scripts/chargeController.sh` muss **einmal manuell** nach `<my-scripts>/chargeController.sh` auf den Jetson kopiert werden
(bewusst nicht Teil von `/deploy`, da das Skript als root läuft) – **vor dem nächsten Reboot**, sonst startet das alte Skript einen unbenannten zweiten Container neben dem benannten.
Nachteil wie bisher: stürzt der Container ab, startet er nicht von selbst neu (bis zum nächsten Reboot).
`weekly-reboot.sh` (Freitag 02:00, `pkill -f python3`) funktioniert weiter; sauberer wäre `docker stop -t 20 chargemanager` – optional, Datei gehört root.

## Bekannte Grenzen
- `/api/status` liefert `charging` (US-2), sofern der Zustand bekannt ist; bei „unbekannt“ (veraltet, Steuerung aus, Secret aktiv) gibt der Preflight nur einen Hinweis. Eine nicht erreichbare Box zählt als „lädt nicht“.
- Alter Docker auf dem Nano: `builder prune` kann fehlen – wird ignoriert.
- Build auf dem Nano ist langsam; bei > 5 min Cross-Build mit `buildx` + `docker save | ssh docker load` erwägen.
