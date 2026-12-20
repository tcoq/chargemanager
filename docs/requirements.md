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

### US-2: Ladestatus in /api/status   [offen]
**Als** Deploy-Agent **möchte ich** sehen, ob gerade geladen wird, **damit** ich keinen Ladevorgang unterbreche.

**Fertig, wenn:**
- [ ] `/api/status` liefert zusätzlich `charging` (bool) und `chargemode`.
- [ ] `scripts/jetson/deploy.sh` wertet das Feld im Preflight aus.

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
