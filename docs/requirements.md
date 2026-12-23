# User Stories

## Vorlage
```
### US-<Nr>: <Titel>   [offen | in Arbeit | ✅ fertig]
**Als** Nutzer **möchte ich** <was>, **damit** <warum>.

**Fertig, wenn:**
- [ ] <prüfbares Kriterium>
```

## Stories

### US-1: Testfundament   [✅ fertig]
**Als** Entwickler **möchte ich** automatische Tests ohne Hardware, **damit** Agenten Änderungen sicher prüfen können.

**Fertig, wenn:**
- [x] `tests/*.py` (Hardware-Skripte) liegen in `tests/manual/`.
- [x] `requirements-dev.txt` mit pytest/pylint existiert; `.venv/Scripts/python -m pytest` läuft lokal.
- [x] Es gibt eine `FakeWallbox` (von `WallboxBase`) und Tests für die Strategien slow/fast/tracked.

Hinweis: `wallboxmanager.main()` ist eine einzige Endlosschleife und daher nicht einzeln testbar; ein Umbau ist laut Code-Stil nicht erlaubt, solange keine Logikänderung dort ansteht.

### US-2: Ladestatus in /api/status   [✅ fertig – deployt (1ed1f00), am Jetson bestätigt: `charging: true` beim Laden]
**Als** Deploy-Agent **möchte ich** sehen, ob gerade geladen wird, **damit** ich keinen Ladevorgang unterbreche.

**Fertig, wenn:**
- [x] `/api/status` liefert zusätzlich `charging` (bool) und `chargemode`.
- [x] `scripts/jetson/deploy.sh` wertet das Feld im Preflight aus (bestehender grep passt, unverändert).

Umsetzung:
- Quelle: Tabelle `wallboxes` (`ischarging`, `timestamp`), die `wallboxmanager.py` je Zyklus für alle drei Boxen schreibt.
- `charging: true`: mindestens eine höchstens 120 s alte Zeile lädt. `charging: false`: alle Zeilen so frisch und keine lädt.
- Sonst fehlt das Feld (deploy.sh meldet „unbekannt“): veraltete oder nie geschriebene Zeile, Tabelle leer/nicht lesbar.
- `controlEnabled=0`: kein Polling, `ischarging` wird auf 0 gesetzt, eine laufende Ladung läuft aber weiter. Das Feld fehlt daher immer.
- Ohne Wechselrichterdaten bleiben 404/500 erhalten, die Antwort enthält trotzdem `charging`/`chargemode`.
- Grenzen: Eine nicht erreichbare Box schreiben die Controller als „lädt nicht“ (frischer Zeitstempel); das ist von „nicht vorhanden“ nicht unterscheidbar und ergibt `false`.
  Bei „unbekannt“ bricht deploy.sh nicht ab (nur Hinweis). Mit aktivierter Authentifizierung liefert der Preflight 403, also ebenfalls „unbekannt“.

### US-3: KEBA-Modbus `slave` → `device_id`   [✅ fertig – auf dem Jetson/KEBA noch nicht verifiziert]
**Als** KEBA-Nutzer **möchte ich**, dass die Register 1001/1020 wirklich gelesen werden, **damit** Status und Leistung nicht nur geschätzt sind.

Befund: `kebap30controller.py` ruft `read_holding_registers(..., slave=...)` auf; pymodbus 3.15 kennt nur `device_id` (solaredge.py nutzt es schon).
Der `TypeError` wird vom `except Exception` verschluckt (nur Debug-Log) → die Werte kommen vermutlich nie an, der KEBA-Fallback (Leistungsschätzung) greift immer.
❓ OFFENE FRAGE: Ist die KEBA im Betrieb? Muss `device_id` (Unit 255) vom Owner an der echten Box getestet werden?

**Fertig, wenn:**
- [x] Beide Aufrufe verwenden `device_id`; Test mit gemocktem Modbus-Client (gleiche Signatur wie pymodbus 3.15) belegt den Aufruf.

### US-4: `getActiveWallboxId()` Spaltenname   [✅ fertig – Verhalten im Betrieb beobachten]
**Als** Owner **möchte ich**, dass die Phasenzahl der aktiven Wallbox in die Mindestleistung einfließt, **damit** 2-/3-phasiges Laden korrekt startet.

Befund: `chargemanagercommon.getActiveWallboxId()` fragt die Spalte `isconnected` ab, die Tabelle heißt `connected` → Fehler wird abgefangen, Rückgabe immer -1 → `minCharge` ist immer 1400 W (1 Phase). Der Test `test_getActiveWallboxId_returns_connected_box` ist bis dahin `xfail`.
❓ OFFENE FRAGE: Gewolltes Verhalten (z. B. weil die Phasen anders gehandhabt werden) oder Bug?

**Fertig, wenn:**
- [x] Abfrage nutzt `connected`; xfail-Marker entfernt; Test für minCharge bei 1/2/3 Phasen ergänzt.

### US-5: Mobile Darstellung der Templates   [verworfen]
Verworfen: Die Umsetzung (Commits 5e333bd bis 6b2a1ab) wurde mit dem Commit „US-5 visuelle Mobil-Änderungen zurückgenommen“ wieder entfernt. Die Weboberfläche entspricht wieder dem Stand vor US-5.
**Als** Nutzer **möchte ich** die Weboberfläche auf meinem iPhone gut lesen und bedienen, **damit** Schrift und Layout die volle Displaybreite nutzen.

**Fertig, wenn:**
- [ ] `templates/index.html` und `templates/settings.html` haben `<meta name="viewport" content="width=device-width, initial-scale=1">`.
- [ ] `static/css/style.css` enthält eine `@media (max-width: 768px)`-Regel mit lesbarer Grundschrift, volle Breite für Buttons und Eingabefelder.
- [ ] Auf dem Handy (<600px) wird das Chart mit kleinerer Höhe und Achsenschrift gezeichnet; Desktop-Werte bleiben unverändert.
- [ ] Settings-Tabelle stapelt Label und Eingabefeld auf kleinen Bildschirmen untereinander.
- [ ] Keine Änderung an Lade-Logik, Sicherheitsgrenzen oder Python-Code; `pytest` bleibt grün.

### US-6: Wallbox-Steuerung per Schalter abschalten   [✅ fertig – Folgepunkte unten]
**Als** Nutzer **möchte ich** in den Settings die gesamte Wallbox-Steuerung ein- und ausschalten können, **damit** ich die Wallboxen komplett aus der Regelung nehmen kann, ohne die Konfiguration zu verlieren.

**Settings-Oberfläche:**
- Neue Überschrift `WALLBOXES` direkt oberhalb von `NRGKICK`, gleiche Darstellung wie die bestehenden Überschriften (`<h3 class="card">`, zentriert, mit `<br>` davor). Farbe analog zu `PULSAR WALLBOX`: `var(--green)`.
- Neue Zeile `Control enabled [0|1]` (Eingabe vom Typ `number`, wie `Enabled [0|1]` bei TP-LINK SMART PLUG), direkt unter der Überschrift `WALLBOXES`.

**Fertig, wenn:**
- [ ] `settings` enthält ein neues Feld `controlEnabled` (Default `1`), gespeichert wie die anderen Settings über `saveSettings()`. Bestehende Datenbanken werden per `CREATE`/`ALTER`-Schritt beim Start ergänzt; `data/` wird dabei nicht manuell angefasst.
- [ ] Bei `controlEnabled = 1` läuft alles exakt wie bisher (Regelung, Strategien slow/fast/tracked, Web-Oberfläche).
- [ ] Bei `controlEnabled = 0` sendet die Regelung keine Befehle an NRGKick, Pulsar und KEBA P30 und fragt sie auch **nicht ab** (kein Status-, Leistungs- oder Ladezustand-Polling). Die Wallboxen werden so behandelt, als wären sie nicht vorhanden.
- [ ] Startseite: Bei `controlEnabled = 0` werden die Lade-Buttons (Disabled/Slow/Fast/Tracked) ausgeblendet, genau wie bei „alle Wallboxen offline“. Statt „Offline“ steht dort der Text **„Charge control disabled in settings“**.
- [ ] Die Umschaltung wirkt ohne Neustart des Dienstes (Settings werden wie bisher über die Dirty-Flags neu gelesen).
- [ ] Ein automatischer Test prüft: Bei `0` gibt es keinen Wallbox-Schreibzugriff (über `FakeWallbox`), bei `1` bleibt das Verhalten unverändert. Keine Hardware-Tests.

**Entschieden:**
- Ein laufender Ladevorgang wird beim Umschalten von `1` auf `0` **nicht** gestoppt. Die Regelung gibt ihn ab (Owner-Entscheidung).

**Offen:**
- Wird der Schalter von der Startseite aus umgeschaltet? Vorschlag: nein, nur in den Settings.

**Hinweise für den PO:** Änderung an der Lade-Logik (`chargemanager.py`, `wallboxmanager.py`) → `architect` vor dem `developer`. Sicherheitsgrenzen bleiben unberührt, aber der Schalter ist eine neue Eingriffsmöglichkeit und braucht einen Test.

**Architektur (architect):**
- `chargemanagercommon.py`: Konstante `CONTROLENABLED='controlEnabled'`, Flag `WALLBOXMANAGER_SETTINGS_DIRTY`; in `initSettingsTable` nach dem CREATE: `PRAGMA table_info(settings)`, fehlt `controlEnabled` -> `ALTER TABLE settings ADD COLUMN controlEnabled integer NOT NULL DEFAULT 1` (bestehende Zeile erhält 1; CREATE und INSERT bleiben unverändert, INSERT nutzt den Default). Neue Hilfsfunktion `isControlEnabled()` (`getSetting`, bei Fehler/fehlendem Key -> 1, d.h. wie bisher).
- `frontend.py`: `saveForm` übernimmt `controlEnabled` in `data` (`request.form.get`, Default "1", nur "0"/"1" zulassen) und setzt `WALLBOXMANAGER_SETTINGS_DIRTY=True`; `renderPage` übergibt `controlEnabled=isControlEnabled()` ans Template.
- `wallboxmanager.main`: Flag-gesteuertes Einlesen am Schleifenanfang (wie andere Module). Bei 0: `continue` vor `readData`/`saveWallboxData`/Steuerung (also kein Polling, kein `setCharging`, kein OFFLINE-Pfad, kein `setChargemode(DISABLED)`), mit `time.sleep(READ_WRITE_INTERVAL_SEC)`. Beim Übergang 1->0 einmalig: je Gerät `setRetryCount(0)`, `set_locked(False)`, `setActiveChargingSession(False)`; Tabelle `wallboxes` auf connected/ischarging/chargingpower=0 (nur DB, kein Gerätezugriff). Im Retry-Loop (`for retry in range(3)`, je 13 s Sleep) vor jedem `setCharging` Flag prüfen und abbrechen. Chargemode in `controls` NICHT ändern.
- `chargemanager.main`: bei 0 `calcEfficientChargingStrategy` überspringen (sonst setzt Batterieschutz weiter den Modus, `chargingPossible` wird geschrieben); Flag über `readSettings` (`CONTROL_ENABLED`).
- `templates/index.html`: `controlEnabled` als JS-Variable; `if (controlEnabled == 0)` -> gleiche Ausblendung wie der Offline-Zweig (Zeilen 140-147), Text „Charge control disabled in settings“ statt „Offline“; Zweig steht VOR der `nrgKickConnectedStatus`-Abfrage. `templates/settings.html`: vor Zeile 259 (NRGKICK) Überschrift `WALLBOXES` (`var(--green)`) + Zeile `Control enabled [0|1]` (type number, id/name `controlEnabled`).
- Tests (`tests/test_control_enabled.py`, FakeWallbox, Controller-Klassen per monkeypatch in `wallboxmanager` ersetzt, `time.sleep` wirft nach 1 Zyklus): 0 -> `setCharging`/`readData` 0 Aufrufe in FakeWallbox, kein Chargemode-Wechsel; 1 -> unverändert (setCharging wird aufgerufen); Umschalten 1->0 stoppt laufende Ladung nicht (kein `setCharging(…, False)`); Migration: alte settings-Tabelle ohne Spalte -> nach `initSettingsTable` Wert 1; `chargemanager` bei 0 schreibt nichts in `controls`; Frontend-Render bei 0 enthält den Text.
- Risiken: (1) Stale `wallboxes`-Zeile (connected/ischarging) würde `isAnyWallboxConnected`, `getActiveWallboxId`, SmartPlug (`isWallboxCharging`) und Startseite fehlleiten -> beim Übergang nullen. (2) OFFLINE-Zähler (3 Fehlversuche -> DISABLED) darf bei 0 nicht laufen -> `continue` vor der Schleife, Zähler reset. (3) Beim Wiedereinschalten mit laufender Ladung und Modus DISABLED stoppt die Regelung diese Ladung (bestehendes Verhalten) -> im Test dokumentieren. (4) Ladung läuft bei 0 unregelt weiter, Strom evtl. hoch (Owner-Entscheidung, Max-Strom-Grenzen hardwareseitig/Wallbox). (5) Mutual-Exclusion-Lock bleibt sonst hängen -> beim Übergang entsperren. (6) Controller-Konstruktion/Dirty-Flags der Controller bleiben unberührt (kein Netzwerk im Konstruktor prüfen/ändern).
- Dateien: `src/chargemanagercommon.py`, `src/frontend.py`, `src/wallboxmanager.py`, `src/chargemanager.py`, `templates/index.html`, `templates/settings.html`, `tests/test_control_enabled.py` (+ ggf. `tests/fakes.py` um Zähler für Aufrufe).

### US-7: Einstellungsseite nach Mockup umbauen   [✅ fertig]
**Als** Nutzer **möchte ich** die Einstellungen in thematischen Karten sehen, mit den Wallbox-Einstellungen ganz oben und 0/1-Werten als Schalter, **damit** ich Werte schneller finde und nicht mit 0/1 hantieren muss.

Vorlage: `docs/mockups/ui-mockup.html` (Abschnitt Einstellungen).

**Fertig, wenn:**
- [ ] Die Einstellungsseite gruppiert die Felder in Karten pro Thema (PV-Tracking, Hausbatterie, Smart Plug, PV-gesteuerter Plug, SolarEdge, Wallboxen, NRGkick, Pulsar, KEBA, Web) und enthält den Log-Bereich unten.
- [ ] Die Karten Wallboxen, NRGkick, Pulsar und KEBA stehen oben.
- [ ] Alle 0/1-Felder (`plugEnabled`, `allowPlugUseBattery`, `controlEnabled`, `authenticationenabled`, `chargemodeauto`) sind Schalter. Beim Speichern kommen weiterhin `0`/`1` an `saveForm` an; Speicherlogik und Validierung bleiben unverändert.
- [ ] Alle bestehenden Felder bleiben erhalten; Feld-`id`/`name` bleiben gleich, damit Speichern und `validateForm()` unverändert funktionieren.
- [ ] Keine Änderung an Lade-Logik, Sicherheitsgrenzen oder Python-Code; `pytest` bleibt grün.
- [ ] Kein neues Framework und keine neue Abhängigkeit (reines HTML/CSS, Stil wie im Mockup).

**Offen:**
- Das Mockup entfernt das Feld „Max. Phasen“ (`chargingphases`). Die Phasenzahl wird aber in der Mindestleistung genutzt (siehe US-4). Entfernen wir das Feld nur aus der Oberfläche, oder bleibt es erhalten? Bis zur Entscheidung bleibt es in der Oberfläche.
- Die Startseite-Zeile „Verbunden mit“ (Wallbox-Name) gehört nicht zu dieser Story. Falls gewünscht, als eigene Story.

**Architektur (architect):**
- Reine Template-/CSS-Änderung. Python, `saveForm`, Feld-`id`/`name` und `validateForm()` bleiben unverändert.
- 0/1-Schalter: Das bestehende `<input type="number">` bleibt Quelle für den Submit und wird per CSS ausgeblendet. Daneben eine Checkbox ohne `name`, die das Zahlenfeld per JS auf 0/1 setzt. Kein `type="hidden"` und keine Checkbox mit `name` (sonst bricht `validateForm()` bzw. `saveForm`, und `controlEnabled` ließe sich nie auf 0 setzen).
- Wallbox-Karten (Wallboxen, NRGkick, Pulsar, KEBA) im HTML nach oben verschieben, nicht per CSS `order`. Alle Felder bleiben in einem `<form name="settingsForm">`.
- Jinja-Werte (`value="{{settings[...]}}"`) unverändert übernehmen. Log-`<textarea>` bleibt außerhalb des Formulars.
- Der doppelte Anführungszeichen-Fehler im `style.css`-Link wird mitkorrigiert.
- Bestehende falsch geschriebene IDs in `validateForm()` (`plugenabled`, `plugstartfromsoc`) bleiben unangetastet, werden aber im Abnahmebericht erwähnt.
- Test: pytest mit Flask-Testclient. `GET /settings` enthält alle `name`-Felder aus `saveForm`; POST mit Toggle-Werten 0/1 wird gespeichert.
- `chargingphases` bleibt in der Oberfläche (`saveForm` liest es hart, und es begrenzt die Phasen der Wallbox-Controller).

**Hinweise für den PO:** `developer` mit Story-Nr. US-7; `tester` danach.

**Dateien:** `templates/settings.html`, `static/css/style.css`.

**Nachtrag (Farben der Überschriften, direkt umgesetzt):** WALLBOXES, NRGKICK, PULSAR WALLBOX und KEBA P30 WALLBOX grün; TP-LINK SMART PLUG und TP-LINK PV CONTROLLED blau; SOLAREDGE rot. Farben wie im Mockup.

### US-8: Startseite nach Mockup umbauen   [offen – Nachbesserung über US-9]
**Als** Nutzer **möchte ich** auf der Startseite die Werte und Lademodi übersichtlich in Karten sehen, **damit** ich den Ladezustand schneller erfasse.

Vorlage: `docs/mockups/ui-mockup.html` (Abschnitt Dashboard), nur mit Daten, die die Startseite heute schon hat.

**Fertig, wenn:**
- [ ] Die Werte (Produktion, Verbrauch, Laden, Batterie-SOC) stehen als Kacheln mit großer Zahl und kleiner Einheit, mit Farbe je Thema wie im Mockup.
- [ ] Die Lademodus-Buttons (Disabled/Slow/Fast/Tracked) sind als Kachelraster dargestellt; der aktive Modus ist deutlich hervorgehoben. Logik und Formular (`/chargemode`, Radio-Felder und IDs) bleiben unverändert.
- [ ] Die Zeilen Netz, Batterie-Leistung, Temperatur, Wechselrichter-Status und Ladeleistung stehen in einer Karte „Netz & System“.
- [ ] Das Diagramm bleibt der Google-Chart mit Daten aus `tempdata`; Achsen- und Titelschrift werden verkleinert (aktuell 30 px), damit es zur Karte passt.
- [ ] Die Anzeigen „Charge control disabled in settings“, „Offline“ und die Wallbox-Anzeige (`loadText()`) funktionieren weiter wie vorher.
- [ ] Keine Änderung an Python-Code oder Ladelogik; `pytest` bleibt grün.
- [ ] Kein neues Framework; reines HTML/CSS/JS im bestehenden Stil.

**Offen:**
- Die Zeile „Verbunden mit: NRGkick Gen2“ aus dem Mockup braucht den Wallbox-Namen. Die Startseite hat diesen Wert heute nicht. Entscheidung vor Umsetzung: weglassen, oder eigene Story für die Datenquelle.
- Der Batterie-Kachelwert im Mockup (82 %) entspricht dem SOC aus `row[6]`. Bestätigen.

**Hinweise für den PO:** Reine Template-/CSS-Änderung, `architect` nicht nötig. `developer` mit US-8; `tester` danach.

**Dateien:** `templates/index.html`, `static/css/style.css`.

### US-9: Startseite an Mockup angleichen (Chart, Icons, deutsche Texte)   [offen]
**Als** Nutzer **möchte ich** die Startseite optisch und textlich wie im Mockup sehen, **damit** sie zur Settings-Seite passt und die Begriffe deutsch sind.

Vorlage: `docs/mockups/ui-mockup.html` (Abschnitt Dashboard). US-8 wird dadurch nicht erfüllt, bis US-9 abgenommen ist.

**Fertig, wenn:**
- [ ] Das Chart sieht aus wie im Mockup: Flächen-Verlauf für Produktion (grün, Verlauf nach unten transparent), Verbrauch rot, Laden orange; dezente Gitterlinien, helle Achsenschrift in gedämpftem Grau, nicht 14 px weiß. Umsetzung mit dem bestehenden Google-Chart (AreaChart, `areaOpacity`), keine neue Bibliothek.
- [ ] Die Lademodus-Buttons zeigen Icon und Text wie im Mockup: „⏸ Aus“, „🐢 Langsam“, „⚡ Schnell“, „☀ PV-Überschuss“. Aktiver Modus mit Verlauf und Glow. Die Unicons werden für diese Buttons nicht mehr genutzt.
- [ ] Die Texte sind deutsch wie im Mockup: „Leistungsverlauf heute“, „Netz & System“, „Produktion“, „Verbrauch“, „Laden“, „Batterie“, „Ladeleistung“, „Wechselrichter“, „Temperatur“, „Batterie-Leistung“, „Einspeisung“.
- [ ] Die Meldung bei deaktivierter Steuerung lautet „Ladesteuerung ist in den Einstellungen deaktiviert“ (statt „Charge control disabled in settings“). Das ändert den Text aus US-6; die Freigabe dafür ist im Entscheid unten vermerkt.
- [ ] Der Offline-Zustand zeigt „Offline“ auf Deutsch, der Ladezustand bleibt über die bestehenden Anzeige-IDs erkennbar.
- [ ] Die Icon-Zeilen der Produktion und des Verbrauchs (Wolke, Stecker) bleiben erhalten.
- [ ] Keine Änderung an Python-Code, Ladelogik oder Formular-IDs; `pytest` bleibt grün.

**Entschieden:**
- Deutsche Texte und Emoji-Icons nach Mockup, der User hat die deutschen Texte ausdrücklich gewünscht.

- Der Owner hat alle deutschen Texte bestätigt, auch die geänderte Meldung bei deaktivierter Steuerung (US-6 nannte früher den englischen Text).
- Das Google-Chart wird durch ein eigenes SVG ersetzt (US-10), damit der Verlauf wie im Mockup aussieht.

### US-10: Startseiten-Chart als eigenes SVG nach Mockup   [zurückgenommen]
Zurückgenommen auf Owner-Wunsch: Das Google-Chart ist wieder aktiv, im Stil des Mockups (AreaChart mit `areaOpacity` 0.15, Farben grün/rot/orange, dunkler Hintergrund, Achsen in gedämpftem Grau 11 px). Der Verlauf nach unten transparent ist damit nur näherungsweise wie im Mockup.
**Als** Nutzer **möchte ich** den Leistungsverlauf so sehen wie im Mockup (Fläche mit Verlauf nach unten), **damit** das Diagramm zur übrigen Oberfläche passt.

**Fertig, wenn:**
- [ ] Das Google-Chart auf der Startseite wird durch ein Inline-SVG ersetzt, das per JavaScript aus `tempdata` gezeichnet wird. Die Daten bleiben gleich: Zeitstempel in Spalte 0, Produktion in Spalte 1, Verbrauch in Spalte 2, Laden in Spalte 3 nur wenn Spalte 4 gleich 1 ist.
- [ ] Produktion als Linie in Grün mit Fläche, die von ca. 35 % Deckkraft nach unten auf 0 ausläuft (SVG-`linearGradient`). Verbrauch in Rot, Laden in Orange, jeweils als Linie.
- [ ] Gitterlinien dezent (rgba 255,255,255 mit 0.06), Beschriftung der Zeitachse in gedämpftem Grau (#8a8fa8), 11 px, mindestens 00:00/12:00/Ende der Daten.
- [ ] Ohne Daten zeigt das Diagramm keinen Fehler, sondern bleibt leer.
- [ ] Keine neue Bibliothek und keine Abhängigkeit (Google Charts wird von dieser Seite nicht mehr geladen, falls nichts anderes es braucht).
- [ ] Die Anzeige-Logik (`loadText()`, Modus-Buttons, Wolke/Stecker) bleibt unverändert; keine Python-Änderung.
- [ ] `pytest` bleibt grün.

**Dateien:** `templates/index.html`.

### US-11: Startseite stürzt bei Fehler in der Chart-Abfrage ab   [✅ fertig]
**Als** Nutzer **möchte ich** die Startseite auch dann sehen, wenn die Chart-Daten nicht gelesen werden können, **damit** ich nicht eine Fehlerseite (500) bekomme.

Befund: In `src/frontend.py` (ca. Z. 60–85) wird `data` im `try` gesetzt. Schlägt die Abfrage fehl, fängt `except` den Fehler ab und loggt ihn, aber `data` bleibt undefiniert. Danach liefert `json.dumps(data)` einen `NameError` und die Startseite antwortet mit 500. Der Fehler existiert seit vor US-10.

**Fertig, wenn:**
- [ ] `data` wird vor dem `try` mit einer leeren Liste initialisiert. Bei einem Fehler wird `[]` zurückgegeben und der Fehler wie bisher geloggt.
- [ ] Ein automatischer Test erzwingt eine Exception in der Abfrage (z. B. über einen Monkeypatch auf die Verbindung) und prüft, dass `GET /` mit HTTP 200 antwortet und das Chart-Array leer ist.
- [ ] Der Chart-Code auf der Startseite (US-10) bleibt unverändert; keine Änderung an Lade-Logik oder Sicherheitsgrenzen.
- [ ] `pytest` bleibt grün.

**Hinweise für den PO:** Kleine Python-Änderung ohne Lade-Logik → `architect` nicht nötig. `developer` mit US-11, danach `tester`.

**Dateien:** `src/frontend.py`, `tests/test_control_enabled.py` oder neue Testdatei unter `tests/`.

**Dateien:** `templates/index.html`, `static/css/style.css`.

### US-12: KEBA meldet „lädt“ ohne Fahrzeug (Phantom-Laden)   [✅ fertig – deployt (f7c5032), an der Box bestätigt: kein Phantom-Start mehr, Statusregister lesbar]
**Als** Nutzer **möchte ich**, dass die KEBA nur dann als ladend gilt, wenn sie wirklich lädt, **damit** ohne Auto kein Ladestart gemeldet, der Lademodus nicht auf SLOW umgestellt und die anderen Wallboxen nicht gesperrt werden.

Befund (Log 2026-12-20, kein Auto gesteckt): „Vehicle initiated charging. Auto-switching to SLOW_MODE“ → `ena 1`/6 A → „Successfully started: 4140W“. Die 4140 W sind die Schätzung 230 V × 6 A × 3 Phasen, keine Messung.
Ursachen in `src/wallbox/kebap30controller.py`:
1. Z. 92 liest das Statusregister an **1001** mit `count=1`. Die Box antwortet auf ungerade Adressen nicht (Hardwaretest `tests/manual/kebap30Test.py`, je ca. 13 s Timeout); die Exception wird nur auf debug geloggt. `keba_state` bleibt immer 0, alle Statuszweige (Z. 131-159) waren nie aktiv.
2. Startwert `_last_is_charging = True` (Z. 29) und Debounce-Zweig Z. 160-161 setzen „lädt“ ohne Statusregister → falscher Auto-Switch auf SLOW (`wallboxmanager.py:188`).
3. Die Leistungsschätzung (Z. 115-118) läuft in `real_power` ein, ergibt > 500 W und damit „lädt“ (Z. 123-127) → Erfolgscheck `wallboxmanager.py:245` besteht; Handshake-Timeout und Status-1-Reset werden unerreichbar.

Messwerte der Box (KC-P30-EC2404E2-L0A, FW 3.10.80, ohne Auto, nach Phantom-Start): Register 1000 (`count=2`) = 1, 1004 = 3 (kein Fahrzeug), 1020 = 0 mW; UDP `report 2`: State 1, Plug 3, AuthON 0, Enable user 1, Curr user 6000. UDP-Antworten kommen nur an Port 7090, die Befehle des Dienstes kommen trotzdem an.
Nachtrag zu US-3: `device_id` funktioniert an der echten Box; nur die Adresse 1001 war falsch.

**Fertig, wenn:**
- [x] Der Ladestatus wird aus Register **1000 mit `count=2`** gelesen (Wert = Low-Word bzw. zusammengesetzt wie die Leistung). 1001 wird nicht mehr gelesen. Kommentar zur Registeradresse korrigiert.
- [x] Ein fehlgeschlagener Statuslesezugriff wird als `warning` geloggt, nur beim Wechsel des Fehlerzustands (keine Log-Flut); der Status gilt dann als „nicht ladend“.
- [x] Ein neuer Controller meldet `isCharging() == False` (Startwert `False`).
- [x] Der Debounce-Zweig setzt nicht mehr pauschal „lädt“, sondern behält den bisherigen Wert.
- [x] Die Leistungsschätzung beeinflusst weder `isCharging()` noch den Erfolgscheck noch die Phasenerkennung; sie wird höchstens als Anzeigewert bei Status 3 genutzt. Bei Status 1 ist `chargingpower` 0.
- [x] Optional: UDP-Timeout in `setCharging` nur noch auf debug loggen (mit Warum-Kommentar).
- [x] `src/wallboxmanager.py` bleibt unverändert; NRGkick/Pulsar unberührt; Sicherheitsgrenzen (Klemmung 6–32 A) unverändert.
- [x] Fake-Tests (ModbusTcpClient, `time.sleep`, UDP-Socket gepatcht), je Test ein Docstring:
  neuer Controller nicht ladend; Read 1000 `[0,1]` → Status 1, `[0,3]` → Status 3, Read an 1001 wird nicht ausgeführt;
  Status 1 + 0 W + angeforderte Ladung → nicht ladend, `chargingpower` 0, `_session_active` False, folgender Stopp sendet `ena 0`;
  Status 3 bei 0 W → ladend; > 500 W → ladend; Status 2 angefordert > 6 Polls → nicht ladend;
  Debounce hält „lädt“ nach echter Ladung; Lesefehler → nicht ladend, Warnung, kein Absturz; Klemmung 6–32 A; UDP-Timeout → `errorcode` 0.
- [x] `pytest` bleibt grün.

**Offen (Owner):**
- Nach dem Fix sendet der Manager im Modus DISABLED keinen Stopp an eine bereits freigegebene Box (`Enable user=1` bleibt). Ein angestecktes Auto würde mit 6 A starten und per „Vehicle initiated charging“ auf SLOW schalten (bestehendes Verhalten). Vorschlag: so lassen.
- Steckerstatus (Register 1004, Bit 2 = Fahrzeug) erst übernehmen, wenn der Fall „Auto gesteckt“ gemessen ist (erwartet 7).

**Risiko:** Ohne den 13-s-Timeout pro Poll ist der Handshake-Timeout (6 Polls in Status 2) in Echtzeit deutlich kürzer und erstmals aktiv. Ein langsam hochfahrendes Auto kann kurz als „nicht ladend“ gelten; der Manager fordert dann erneut an.

**Architektur (architect):** Änderungen nur in `src/wallbox/kebap30controller.py`, Reihenfolge: Statusregister (Pflicht) → Startwert → Debounce → Schätzung → optional UDP-Log. Kein Bind auf UDP-Port 7090 (Kollision im Docker). `ena 0` ohne neuen Code: mit lesbarem Status 1 setzt Z. 157-159 `_session_active` zurück, der nächste Stopp läuft in den `ena 0`-Zweig. RFID-Kommentar (Z. 197-201) bleibt, der Code soll auch für Boxen mit RFID gelten.

**Dateien:** `src/wallbox/kebap30controller.py`, bestehende Testdatei `tests/test_kebap30controller.py` (aus US-3) erweitern und an die neue Adresse anpassen.

### US-13: KEBA ohne Fahrzeug wie NRGkick behandeln (keine endlosen Startversuche)   [✅ fertig – an der Box mit Auto gemessen (2026-12-23)]
**Als** Nutzer **möchte ich**, dass die KEBA ohne angestecktes Auto nicht in jedem Zyklus erneut gestartet wird, sondern das System wie bei der NRGkick nach einigen Zyklen auf DISABLED geht, **damit** die Regelschleife nicht blockiert und das Log nicht vollläuft.

Befund (Log 2026-12-20 14:50, nach Deploy von US-12, Modus SLOW, kein Auto): Je Zyklus „Control Trigger“ → 3× „Sending ENA 1“ mit 13 s Wartezeit → „Start attempt unsuccessful … retrying next cycle“ (ca. 50 s Blockade pro Zyklus, auch für NRGkick/Pulsar).
Ursache: Es gibt zwei Wege nach DISABLED in `wallboxmanager.py`:
1. Offline-Pfad (Z. 279-298): `isAvailable()` dreimal False → DISABLED.
2. Fehlgeschlagener Start (Z. 260-272): DISABLED nur, wenn vorher eine Session lief („vehicle full“); sonst endlos „retrying next cycle“.
NRGkick: `available` = `Info.Connected` (`nrgkickcontroller.py:204`, vermutlich „Fahrzeug verbunden“) → ohne Auto Offline-Pfad → DISABLED. KEBA: `available` = Modbus-Verbindung steht → ohne Auto immer verfügbar → Pfad 2 → endlos. Pulsar: `available` = MQTT online/offline, vermutlich wie KEBA.

**Lösung (nach Architekt und KEBA-Doku):** Die KEBA meldet `isAvailable() == False`, wenn sicher kein Fahrzeug steckt: Steckerregister 1004 lesbar **und** Bit 2 (Fahrzeug) nicht gesetzt **und** weder Status 2/3 noch gemessene Leistung > 500 W. Dann greift der bestehende Offline-Pfad ohne Änderung an `wallboxmanager.py`. Status 1 allein reicht nicht (laut Doku auch „durch Autorisierung oder anderen Mechanismus gesperrt“, z. B. nach `ena 0` mit gestecktem Auto).

**Fertig, wenn:**
- [x] Steckt kein Fahrzeug (Register 1004 Bit 2 = 0, z. B. Wert 3), meldet die KEBA `isAvailable() == False`, `isconnected` 0, und Session/Anforderung werden zurückgesetzt. Der Dienst sendet keine wiederholten Startversuche; das System geht nach dem bestehenden Offline-Zähler auf DISABLED.
- [x] Das Steckerregister wird gelesen, wenn der Status nicht 2/3 ist oder nicht lesbar war (nicht nur bei Status 1: nach einer Sperre meldet die Box laut Doku ggf. Status 5 „suspended“).
- [x] Steckt ein Fahrzeug (Bit 2 = 1, Wert 5/7), bleibt die KEBA verfügbar – auch bei Status 1/5 nach `ena 0`, damit ein späterer Start wieder `ena 1` senden kann (kein Deadlock).
- [x] Status 2/3 oder gemessene Leistung > 500 W bedeuten immer „verfügbar“, unabhängig vom Steckerwert.
- [x] Steckerregister nicht lesbar → Box bleibt verfügbar wie heute (kein DISABLED durch einen einzelnen Fehlgriff), Warnung nur beim Wechsel. Statusregister nicht lesbar → das Steckerregister entscheidet (Owner-Entscheidung, sicherer Fehlerfall: eher kein Start). Modbus nicht erreichbar → offline wie bisher.
- [x] `wallboxmanager.py`, NRGkick und Pulsar unverändert; Sicherheitsgrenzen (6–32 A) unverändert.
- [x] Fake-Tests (siehe Architektur) mit Docstring je Test; `pytest` bleibt grün.

**Entschieden (Owner, 2026-12-20):** Verhaltensänderung akzeptiert (wie NRGkick). Messung mit gestecktem Auto vor dem Deploy nicht verlangt („Logik hat schon funktioniert“); Restrisiko: liefert 1004 bei gestecktem Auto kein Bit 2, gilt die Box als nicht verfügbar und lädt nicht → dann `/rollback`.
- Verhaltensänderung: „Modus vorwählen, dann Auto anstecken“ funktioniert danach wie bei der NRGkick nicht mehr dauerhaft. Ohne Auto geht das System nach ca. 3 Zyklen (≈ 20–30 s) auf DISABLED. Steckt man danach an, startet die Box nur von selbst, wenn sie noch freigegeben ist (`Enable user=1`) → „Vehicle initiated charging“ → SLOW; war sie mit `ena 0` gesperrt, muss der Modus neu gewählt werden.
- Der Offline-Pfad schaltet das ganze System auf DISABLED, auch wenn an einer anderen Box ein Auto steckt, das noch nicht lädt.

**Nicht Teil dieser Story (eigene Stories):**
- Pause-Pfad sendet nur `curr 0`; laut Doku (UDP `curr` und Modbus 5004) sind nur 6000–63000 mA gültig → Pause wirkt vermutlich nicht, Ladung liefe weiter. Sicherheitsrelevant.
- Status 4 (Fehler) wird nicht gesondert behandelt („Fehler → Laden stoppen“).
- KEBA-Failsafe (Register 5016/5018/5020) als Absicherung bei Ausfall des Jetson.
- Pulsar: `available` = MQTT online/offline, gleiches Problem.

**Hinweise für den PO:** Änderung an der Lade-Logik → `architect` vor dem `developer`.

**Architektur (architect):**
- Vorschlag „Status 1 = nicht verfügbar“ verworfen: Status 1 heißt auch „Auto steckt, aber `ena 0`“. Dann würde nie wieder `setCharging`/`ena 1` gesendet (Guard in `setCharging`) → Auto bliebe dauerhaft gesperrt.
- Stattdessen KEBA-lokal in `kebap30controller.py`, `wallboxmanager.py` bleibt unverändert: Fahrzeug da = Status 2/3 **oder** gemessene Leistung > 500 W **oder** Steckerregister 1004 (`count=2`) Bit 2. Nur wenn kein Status 2/3, keine Leistung > 500 W, Stecker lesbar **und** Bit 2 fehlt (Review: nicht nur bei Status 1, siehe Status 5 „suspended“): am Ende von `readData` (nach `last_data.update`) `_handle_offline()` aufrufen → bestehender Offline-Pfad → nach 3 Zyklen DISABLED, Startschleife wird nie betreten.
- Steckerregister nur lesen, wenn Status nicht 2/3 oder nicht lesbar (spart 0,8 s im Normalfall). Lesefehler von Status oder Stecker → „unbekannt“, Box bleibt verfügbar wie heute (kein DISABLED durch einen einzelnen Fehlgriff), Warnung nur beim Wechsel.
- Nebenwirkungen: Box bleibt mit `ena 1`/6 A freigegeben (wie heute); Anstecken → Bit 2 → verfügbar → „Vehicle initiated charging“ wie bisher. Oberfläche zeigt „getrennt“ wie bei der NRGkick. Der Offline-Pfad schaltet das ganze System auf DISABLED, auch wenn eine andere Box gerade ein Auto hat, aber noch nicht lädt (heute schon so bei NRGkick/Pulsar, durch die KEBA häufiger). Nach dem ersten DISABLED bleibt `retryCount` bei 4: erneutes SLOW ohne Auto bewirkt nichts (wie bei der NRGkick).
- Pulsar hat dasselbe Problem (`available` = MQTT online/offline) → eigene Story.
- **Doku bestätigt (KEBA P30 Modbus TCP Programmers Guide V1.07, veröffentlicht 12.2025):** Register 1000 Status 1 = „nicht mit Fahrzeug verbunden, durch Autorisierung **oder einen anderen Mechanismus** gesperrt“. Register 1004: 0 kein Kabel, 1 Kabel an Box, 3 an Box verriegelt (nicht am Fahrzeug), 5 an Box und Fahrzeug (nicht verriegelt), 7 an Box und Fahrzeug verriegelt → Bit 2 = Fahrzeug. Register sind UINT32, max. 2 Wörter pro Lesezugriff, Unit-ID 255, Leseintervall > 0,5 s empfohlen.
- **Gate vor dem Developer** (durch die Doku abgeschwächt, Bestätigung an der eigenen Firmware empfohlen): Steckerwert mit angestecktem Auto messen (`tests/manual/kebap30Test.py --note "Auto gesteckt"`), erwartet Bit 2 gesetzt (5 oder 7); möglichst auch bei gesperrter Box (`ena 0`).
- Tests (Fakes): Status 1 + Stecker 3 → nicht verfügbar, `isconnected` 0, Session zurückgesetzt; Status 1 + Stecker 5/7 → verfügbar; Status 5 + Stecker 3 → nicht verfügbar, Status 5 + Stecker 7 → verfügbar (Review); Status 2/3 liest den Stecker nicht; Status 2/3 und > 500 W → verfügbar; Status- bzw. Steckerlesefehler → verfügbar, eine Warnung; Modbus-Connect-Fehler → nicht verfügbar; nach „kein Fahrzeug“ sendet ein Start wieder `ena 1`/`curr 6000`; Klemmung 6–32 A, bei nicht verfügbarer Box `errorcode` 1 ohne UDP; optional Manager mit `FakeWallbox`: 3 Zyklen nicht verfügbar → DISABLED.
- Offen (Tester, niedrig): End-to-end-Test über den Manager (3 Zyklen nicht verfügbar → DISABLED) fehlt; nur Controller getestet.

**Messung mit Auto (2026-12-23, `kebap30Test.py`, nur lesend, während des Ladens):** Register 1000 = 3, 1004 = 7 (Bit 2 gesetzt, Gate bestätigt), 1020 = 9965 W, Ströme 14,1/14,2/14,6 A bei Vorgabe 15 A (3 Phasen), UDP `report 2`: State 3, Plug 7, Curr user 15000; UDP-Antwort nur an Port 7090. Noch nicht gemessen: gesperrte Box (`ena 0`) mit gestecktem Auto.

### US-14: Deployment beschleunigen   [✅ fertig – gemessen: 45 s bzw. 42 s pro Deploy, pip aus dem Cache]
**Als** Entwickler **möchte ich**, dass `deploy.sh` schneller durchläuft, **damit** Änderungen schneller live sind, ohne die Sicherheitsabfragen (Ladevorgang, Healthcheck, Rollback) zu lockern.

**Fertig, wenn:**
- [x] Der Builder-Stage (`pip install`) wird als Tag `:deps` gebaut und mit `--cache-from` für den Hauptbuild genutzt; `cleanup.sh` löscht `:deps` nicht. Build-Fehler (auch des deps-Builds) → „Container nicht angefasst“, Exit 4.
- [x] Preflight (SSH-Test, freier Platz, Docker-Version) in einem SSH-Aufruf; Meldungen und Exit-Codes (2 SSH) unverändert.
- [x] Der Status-Abruf (`/api/status`) läuft parallel zu Transfer/Build und wird vor dem Containertausch ausgewertet; `charging=true` ohne `--force` → Abbruch (Exit 3) vor jedem Stoppen (`:latest` wird auf `:previous` zurückgesetzt).
- [x] Stoppen alter und benannter Container in einem SSH-Aufruf; Stop-Timeout `-t 10` → `-t 8`.
- [x] Healthcheck-Wartezeiten unverändert (keine redundanten SSH-Aufrufe vorhanden).
- Prüfung nur mit `bash -n`; Skripte wurden nicht ausgeführt.

### US-15: KEBA-Pause wirksam machen   [deployt (aeb6880) – Pause und Autowechsel an der Box noch zu prüfen]
**Als** Nutzer **möchte ich**, dass die KEBA bei einer Pause wirklich aufhört zu laden, **damit** ohne PV-Überschuss oder bei deaktivierter Ladung kein Netzstrom bezogen wird.

Befund (Code und Doku, nicht an der Box gemessen): Der Pause-Zweig in `KebaP30Controller.setCharging` sendet nur `curr 0`, solange die Session offen ist. Laut KEBA-Doku (UDP `curr`, Modbus 5004) sind nur 6000–63000 mA gültig; die Pause wirkt vermutlich nicht. **Sicherheitsrelevant.**

**Fertig, wenn:**
- [ ] Nach einer Pause lädt die Box nicht mehr (`isCharging() == False` aus gemessener Leistung/Status).
- [ ] Nach der Pause kann die Ladung ohne neues Anstecken wieder gestartet werden (kein Deadlock). Ob eine RFID-Transaktion offen bleiben muss, ist zu klären.
- [ ] Sicherheitsgrenzen (6–32 A) unverändert; Fehler → Laden stoppen.
- [ ] Kurzer Modbus-Ausfall (Log 2026-12-23 09:01): die Box gilt dann scheinbar als „nicht ladend“; eine fällige Pause darf dadurch nicht unterbleiben.
- [ ] Nach Pause, fertigem Laden oder DISABLED startet das Laden, wenn ein neues Auto angesteckt wird (Owner: „nach pause, fertigem laden und wenn ich dann ein neues auto anstecke soll auch das laden beginnen“). Das angesteckte alte Auto bleibt dabei pausiert.
- [ ] Fake-Tests; Messung an der echten Box durch den Owner.

**Architektur (architect, 2026-12-23):** Pause = Stopp = `ena 0`; sobald sicher kein Auto steckt, gibt der Controller die Box wieder frei. Änderungen nur in `kebap30controller.py` (`setCharging`, `readData`); **`wallboxmanager.py` wird nicht geändert**, NRGkick und Pulsar auch nicht.

*Befehle (Doku-Stand; „unbelegt“ = aus Erinnerung bzw. Annahme, nicht am Dokument oder an der Box geprüft):*
| Variante | Wirkung | Bewertung |
|---|---|---|
| `curr 0` / Modbus 5004 = 0 | Laut Doku nur 6000–63000 mA gültig; 0 wird vermutlich abgelehnt, alter Wert bleibt (unbelegt) | verworfen |
| `ena 0` (entspricht Modbus 5014 = 0) | Sperrt die Ladung; Folgestatus vermutlich 5, evtl. 1 (unbelegt) | **gewählt** |
| `currtime 0 1` | Soll 0 mA erlauben (unbelegt) | nur Reserve, falls `ena 0` in der Messung versagt |
| `curr 6000` | Lädt mit ca. 4 kW (3 Phasen) weiter | keine Pause |
| Modbus 5014 statt UDP | Gleiche Wirkung, neuer Schreibpfad | unnötig |

- UDP-Guide nennt vermutlich mindestens 2 s Wartezeit nach `ena 0` (unbelegt); durch die 13 s im Manager eingehalten.
- RFID: Die Box hat `AuthON 0`, `Authreq 0` (`report 2`), es ist also keine Transaktion offenzuhalten. Dass `ena 0` eine RFID-Transaktion beendet (heutiger Docstring), ist unbelegt; zum Beenden gibt es laut Doku einen eigenen Befehl `stop` (unbelegt). Für Boxen mit RFID ist der Wiederanlauf ungetestet → im Docstring so vermerken.

*Änderungen in `setCharging`:*
1. Stopp-Zweig: Die Unterscheidung nach `_session_active` entfällt. Immer nur `ena 0` (kein `curr 0`), dann `last_set_limit_a = 0`, `_charging_requested = False`, `_session_active = False`.
2. Stopp-Zweig: `last_valid_power = 0`. Das startet nur den Glättungsfilter neu, der nächste Poll übernimmt den Rohmesswert. Sonst bleibt der geglättete Wert über 500 W (10 kW → 2 kW → 400 W) und die Pause gelingt erst im 3. Versuch. Ignoriert die Box den Befehl, zeigt der nächste Poll wieder die volle Leistung.
3. Start-Zweig: `ena 1` senden bei `not self._session_active or not self._last_is_charging`. Sonst wird ein verlorenes UDP-Paket `ena 1` nie wiederholt (Box bleibt gesperrt). `ena 1` doppelt ist unschädlich.
4. Docstring und Warum-Kommentare (Englisch) an die neue Logik anpassen.

*Änderungen in `readData`:*
5. Freigabe: im vorhandenen Zweig `if no_vehicle:` (nach `_handle_offline()`) eine neue Methode `_release_box()` aufrufen. Sie sendet `ena 1`, 0,6 s später `curr 6000`, und setzt `last_set_limit_a = 0`. Session- und Request-Flag bleiben False. Sendefehler werden abgefangen und geloggt.
   - Bei **jedem** Poll ohne Auto senden, nicht nur einmal. Das übersteht verlorene UDP-Pakete, Dienstneustart und Box-Neustart ohne gemerkten Zustand. Info-Log nur beim ersten Mal je Abwesenheit.
   - `no_vehicle` gilt nur, wenn 1004 gelesen wurde und Bit 2 fehlt (US-13). Lese- oder Verbindungsfehler geben nie frei.
   - `last_set_limit_a = 0` erzwingt, dass der Manager beim nächsten Auto den Sollwert neu sendet (sonst bliebe z. B. FAST bei 6 A, wenn das Level noch 15 ist).
6. Modbus-Aussetzer (Log 09:01, zeitgleich lief das Messskript): Scheitern Status **und** Leistung in einem Poll, bleibt `_last_is_charging` unverändert (kein Messwert = keine Änderung). So wird eine fällige Pause weder übersprungen noch fälschlich als erfolgreich gemeldet. Ein neuer Controller bleibt „nicht ladend“ (US-12).

*Fälle:*
| Fall | Verhalten |
|---|---|
| Pause in TRACKED, dasselbe Auto | `ena 0`, bleibt gesperrt; bei Überschuss sendet der Start `ena 1` + `curr` |
| DISABLED durch Nutzer, dasselbe Auto | `ena 0`, bleibt gesperrt (kein Netzbezug) |
| Auto voll | Sendet der Manager den Stopp („vehicle full“), ist die Box bis zum Abstecken gesperrt; sonst bleibt sie frei |
| Abgesteckt (nach jedem der Fälle) | 1004 ohne Bit 2 → Freigabe; nach 3 Zyklen DISABLED (US-13) |
| Neues Auto | Box lädt mit 6 A → „Vehicle initiated charging“ (Zeile 187) → SLOW; `activeChargingSession` ist nach dem Offline-Pfad bzw. erfolgreichem Stopp False |
| Neues Auto, später kein Überschuss (TRACKED) | Pause wie oben; gewollt |
| Dienstneustart ohne Auto | Erster Poll gibt frei |
| Dienstneustart, gesperrtes Auto steckt | Keine Freigabe; DISABLED bleibt, sonst entscheidet die Strategie |

*Lücken (bewusst, kein Code):*
- **Schneller Autowechsel zwischen zwei Polls** (Abstände bis ca. 40 s, wenn eine andere Box im Retry steckt): Das Abstecken wird nicht bemerkt. In SLOW/FAST/TRACKED sendet der nächste Start trotzdem `ena 1`. Nur in DISABLED bleibt das neue Auto gesperrt, bis ein Modus gewählt wird. Setzt die Box beim Abstecken `Enable user` selbst zurück (Messung 5), entfällt die Lücke.
- **Steuerung abgeschaltet** (`controlEnabled=0`): kein Polling, keine Befehle (US-6). Eine vorher pausierte Box bleibt gesperrt, auch für ein neues Auto. Nach dem Einschalten ohne Auto wird sofort freigegeben; steckt dann schon das neue Auto, muss ein Modus gewählt werden. Eine Freigabe beim Abschalten würde das alte Auto aus dem Netz laden.
- Lädt gerade eine andere Box, ist die KEBA gesperrt (`locked`) und ein neu angestecktes Auto lädt ungeregelt mit 6 A parallel (wie heute).

*Zusammenspiel:*
- Erfolgscheck (`wallboxmanager.py:244`): Pause gilt nach zwei Polls unter 500 W als erfolgreich (Debounce, also 2. Versuch, ca. 27 s). Bleibt die Box in Status 3, gilt sie weiter als ladend → Messung.
- US-13: Mit gestecktem Auto (1004 Bit 2) bleibt die Box auch in Status 1/5 verfügbar, ein Start sendet wieder `ena 1` + `curr`. Verliert 1004 nach `ena 0` das Bit 2, entsteht ein Deadlock → Messung.
- Pause im Modus TRACKED setzt `activeChargingSession` auf False, ein langsamer Wiederanlauf führt daher nicht zu „vehicle full“/DISABLED. Wie bisher nach einem Stopp wird der Stopp je Zyklus wiederholt (Level 0 ≠ Zielwert, 13 s Blockade); nicht Teil dieser Story.
- Die Sperre gilt nur für das gesteckte Auto; die Freigabe beim Abstecken erhält „anstecken → lädt“.

*Risiken Hardware-Sicherheit:*
- Max-Strom 6–32 A und Phasenerkennung unverändert (Klemmungstest vorhanden). `ena 1` kurz vor `curr` kann für ca. 0,6 s den alten Sollwert freigeben (unbelegt, Reihenfolge wie bisher).
- SOC-Grenzen liegen in `chargemanager.py`, unverändert; sie wirken auf die KEBA erst durch eine funktionierende Pause.
- Verlorenes `ena 0`: `isCharging()` bleibt True, der Manager sendet erneut. Sendefehler → `errorcode` 2.
- Freigabe bei falsch gelesenem Stecker (Bit 2 fehlt trotz Auto) würde die Pause bei jedem Poll aufheben → Messung 1 und 3 sind zwingend.
- Lesefehler von Status und Leistung: letzter Ladezustand bleibt (Punkt 6); bei dauerhaftem Ausfall wird der Stopp je Zyklus wiederholt (sichere Richtung).
- Scheitert schon der Modbus-Connect, gilt die Box als offline und bekommt keinen Stopp; nach 3 Zyklen DISABLED, beim Wiederkehren schaltet ein noch ladendes Auto auf SLOW (heutiges Verhalten). Ebenso fällt der Jetson aus: Failsafe, eigene Story. Status 4 (Fehler) bleibt eigene Story; „Fehler → stoppen“ deckt hier nur fehlgeschlagene Befehle ab.
- Häufiges Schalten belastet Schütz und Auto; manche Autos wachen nach einer Pause nicht auf (unbelegt für dieses Auto) → Messung.

*Gate vor dem Developer (Owner, Auto gesteckt und ladend):* Steuerung in den Einstellungen abschalten, damit der Dienst nicht dazwischenfunkt. Befehle senden mit `python -c "import socket; socket.socket(2, 2).sendto(b'ena 0', ('<KEBA-IP>', 7090))"`, ablesen mit `kebap30Test.py --note "..."`.
1. `ena 0`, nach ca. 15 s und 60 s messen: 1000 (erwartet 5 oder 1, nicht 3), 1004 (erwartet Bit 2, 5/7), 1020 (erwartet 0), `report 2` `Enable user` (erwartet 0).
2. `ena 1`, dann `curr 6000`: lädt das Auto ohne Umstecken wieder, nach wie vielen Sekunden?
3. Schritt 1 und 2 nach mindestens 15 min Pause wiederholen.
4. Optional zum Beleg des Befunds: `curr 0` während des Ladens, Leistung nach 30 s.
5. Neu: Nach `ena 0` das Auto abstecken (kein weiterer Befehl): 1004 (erwartet 1, 3 oder 0), 1000, `report 2` `Enable user` (bleibt 0 oder wird von selbst 1?).
6. Neu: Box mit `ena 0`, kein Auto: `ena 1`, `curr 6000` senden, `Enable user=1` prüfen, dann Auto anstecken: lädt es ohne weiteren Befehl, mit ca. 6 A?
7. Neu, bei Gelegenheit (blockiert den Developer nicht): volles, noch gestecktes Auto: 1000, 1004, 1020.

*Tests (Fakes, je mit Docstring, `tests/test_kebap30controller.py`):* Pause bei offener Session sendet genau `ena 0`, Flags zurückgesetzt; nach Pause mit ca. 10 kW und dann 0 W ist `isCharging()` nach zwei Polls False; ignorierter Stopp (Leistung bleibt) → weiter ladend; nach Pause mit Status 5 und 1 bei Stecker 7 verfügbar, Start sendet `ena 1` + `curr`; offene Session ohne Laden sendet `ena 1` erneut, beim Laden nur `curr`; Sendefehler → `errorcode` 2; Klemmung 6–32 A (vorhanden). Freigabe: ohne Auto (1004 = 3) sendet jeder Poll `ena 1`, `curr 6000` (auch beim neuen Controller = Dienstneustart); bei Stecker 5/7, Status 2/3, Stecker- oder Connect-Fehler wird nichts gesendet; nach Freigabe ist `getChargingLevel()` 0; Sendefehler bei der Freigabe bricht `readData` nicht ab; Status und Leistung unlesbar → `isCharging()` bleibt True bzw. beim neuen Controller False. Die `keba`-Fixture muss den UDP-Fake immer einsetzen, sonst sendet `readData` im Test echte Pakete.

**Messung an der Box (Owner, 2026-12-23, Auto gesteckt, Steuerung dabei noch an):** `ena 0` während des Ladens: nach Test ca. 1 und 2 min Register 1000 = 5, 1004 = 7, 0 W, `Enable user` = 0, Sitzungsenergie unverändert. `ena 1` + `curr 6000`: Auto lädt ohne Umstecken wieder (Dauer nicht gemessen). Offen: Abstecken nach `ena 0`, Freigabe ohne Auto + Neuanstecken, Wiederanlauf nach >= 15 min.

**Dienst-Log dazu (09:09–09:12):** Bei gesperrter Box sendet der Dienst nur `curr` (kein `ena 1`), nach 3 Versuchen „vehicle full“ → DISABLED. Danach Pause per `curr 0` (09:10:16): `Curr user` wechselt von 15000 auf 6000 → Indiz, dass `curr 0` nicht pausiert, sondern auf 6 A begrenzt (Leistung dabei nicht messbar, Box war gesperrt). Nach manuellem `ena 1` meldet der Dienst 09:11:55 „Vehicle initiated charging“ → SLOW, 3800 W.

### US-16: Winter-Standard „Schnell“ beim Anstecken   [✅ fertig – deployt (aeb6880)]
**Als** Nutzer **möchte ich** in einem selbst einstellbaren Winterzeitraum beim Anstecken automatisch schnell laden, **damit** das Auto bei fehlendem PV-Strom zügig voll ist.

Owner-Wunsch: „wenn ich einen stecker einstecke geht er per default auf slow. ich will in den wintermonaten ab 10. november bis 10.02. eigentlich immer mit fast laden [...] ohne an festen daten zu hängen“.

Befund (Code): Der Standard steckt nur in `wallboxmanager.py` Z. 187-191 (Modus DISABLED, Box lädt von selbst, keine Session → SLOW). Ein anderer gewählter Modus bleibt beim Anstecken bestehen. SLOW kann in `chargemanager.py` automatisch auf TRACKED wechseln (und zurück), FAST wird nie automatisch verlassen.

**Owner-Entscheidung (Variante B, einstellbarer Zeitraum):** FAST nur, wenn heute im Zeitraum **und** Hausbatterie-SOC < 20 % (feste Konstante `WINTER_FAST_MAX_SOC`, kein Einstellungsfeld). Sonst SLOW; ebenso bei unbekanntem, nicht lesbarem, veraltetem (> 4 min) oder unplausiblem SOC. Quelle wie in `chargemanager.py`: `modbus.soc`, Maximum der letzten 4 min. Prüfung nur im Moment des Eigenstarts, kein späteres automatisches Umschalten; ein manuell gewählter Modus gewinnt.

**Fertig, wenn:**
- [ ] SOC 19 % im Zeitraum → FAST, SOC 20 % → SLOW; SOC fehlt/veraltet/unlesbar/außerhalb 0–100 → SLOW.
- [ ] Passt beim Eigenstart der Zeitraum, aber die Batteriebedingung verhindert FAST, erklärt ein INFO-Log (englisch) den Grund: SOC-Wert und 20-%-Grenze bzw. warum der SOC unbekannt ist. Außerhalb des Zeitraums keine solche Meldung.
- [ ] Einstellungsseite, Karte Wallboxen: „Fast by default from“ / „to“ (englisch wie die übrige Seite, TT.MM, vorbelegt 10.11 und 10.02); gilt ohne Neustart. Beide leer = Funktion aus.
- [ ] Liegt heute im Zeitraum (Grenzen inklusive, über den Jahreswechsel) und ist der SOC < 20 %, schaltet „Vehicle initiated charging“ auf FAST, sonst wie bisher auf SLOW.
- [ ] Ungültige oder unlesbare Werte → SLOW.
- [ ] Ein manuell gewählter Modus wird nicht überschrieben; der Zeitraum wirkt nur im Moment des Auto-Switch.
- [ ] Sicherheitsgrenzen unverändert (FAST = 15 A wie bisher, KEBA-Klemmung 6–32 A), `chargemanager.py` und Controller unverändert.
- [ ] Fake-Tests je Kriterium; `pytest` bleibt grün.

**Bekannte Folgen (heutiges FAST-Verhalten, nicht Teil der Story):**
- **Hausbatterie:** Der Dienst schreibt nichts an den SolarEdge und der Batterieschutz greift in FAST nie. Die 20-%-Bedingung gilt nur beim Start; eine danach geladene Batterie kann ins Auto entladen werden, sofern der Wechselrichter das nicht verhindert (nicht gemessen).
- Der Smart Plug wird abgeschaltet, solange das Auto in FAST lädt (`smartplug.py` Z. 189-196).

**Zusammenspiel:** US-13: nach dem Abstecken geht das System auf DISABLED, das nächste Auto bekommt wieder den Standard (Pulsar: Modus bleibt ggf. stehen). US-15: Freigabe lädt zuerst mit 6 A, dann 15 A. US-15 vor oder mit US-16 deployen: solange die Pause nicht wirkt, könnte eine weiterladende Box auf FAST statt SLOW springen.
