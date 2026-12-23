# Architektur der aktuellen Story

US-16: Winter-Standard „Schnell“ beim Anstecken (umgesetzt, Variante B; der US-15-Plan steht vollständig in `docs/requirements.md`).

**Dateien:**
- `chargemanagercommon.py`: Settings `winterFastFrom`/`winterFastTo` (TEXT `TT.MM`, Default `10.11`/`10.02`, Migration per `ALTER TABLE` wie `controlEnabled`); `getDefaultChargemode(today)` -> FAST nur im Zeitraum (inklusive, Jahreswechsel) und Hausbatterie-SOC < `WINTER_FAST_MAX_SOC` (20 %), sonst bzw. bei leer/ungültig SLOW; `getHouseBatterySoc()` (`modbus.soc`, Maximum der letzten 4 min; fehlt/unplausibel -> None + Grund -> SLOW). Im Zeitraum erklärt ein INFO-Log, warum FAST nicht genommen wird.
- `wallboxmanager.py`: nur im Zweig „Vehicle initiated charging“ SLOW durch `getDefaultChargemode(datetime.now(tz).date())` ersetzen, Modus loggen; vorher Modus neu lesen, eine inzwischen getroffene Nutzerwahl gewinnt.
- `frontend.py` (`saveForm`, fehlendes Feld nicht überschreiben), `templates/settings.html` (zwei Felder in Karte Wallboxen).

**Tests** (`tests/test_default_chargemode.py`): Grenztage 09.11/10.11/31.12/01.01/10.02/11.02; Zeitraum ohne Jahreswechsel; leer/ungültig -> SLOW; SOC 19/20 %, fehlend/veraltet/unplausibel; Log-Meldung (caplog); Migration; Speichern; Manager mit `FakeWallbox`: DISABLED + Eigenstart -> FAST/15 A bzw. SLOW/6 A; gewählter Modus bleibt.

**Sicherheit:** Max-Strom/Phasen unverändert; SOC wird nur beim Eigenstart geprüft; danach hat FAST keinen SOC-/Batterieschutz (Hausbatterie kann ins Auto entladen).
