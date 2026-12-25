# Tech Stack & Coding-Regeln

Verbindlich für alle Agenten. Kurz halten – veraltete Punkte überschreiben.

| Bereich | Festlegung |
|---|---|
| Sprache | Python 3.11 (Image `python:3.11-slim`, Ziel: Jetson Nano, arm64) |
| Web | Flask 2.2 + Jinja-Templates (`templates/`, `static/`), Port 5000 |
| Geräte | pymodbus 3.15 (SolarEdge, KEBA), paho-mqtt (Pulsar), requests (NRGkick) |
| Daten | SQLite in `/data` (Volume), Settings in `.properties` |
| Nebenläufigkeit | Threads (`main.py`) – kein asyncio-Umbau |
| Deployment | Docker, `--network host`, Container `chargemanager`, Volume `/data` |
| Tests | pytest + Fakes (`requirements-dev.txt`, nicht im Image, lokale `.venv`); `tests/conftest.py` biegt die DB auf eine Temp-Datei um, `tests/fakes.py` enthält `FakeWallbox`; Hardware-Skripte nur in `tests/manual/` |

## Ordner
```
src/                 Module (flach) ; src/wallbox/ ein Controller pro Wallbox-Typ von WallboxBase
tests/               automatische Tests (pytest, ohne Netzwerk)
tests/manual/        Hardware-Skripte (nur User, nie Agenten)
scripts/jetson/      Deploy/Status/Cleanup/Rollback
docs/                requirements, architektur, jetson, Analyse
```

## Code-Stil (verbindlich, hat Vorrang vor allen anderen Regeln)
Der Owner will seinen Code weiter selbst verstehen. Deshalb:
1. **Struktur und Stil nicht anfassen.** Keine Umstrukturierung, kein Umbenennen, keine Formatierung, kein Import-Sortieren, keine Pylint-/„Clean-Code“-Aufräumaktionen an bestehendem Code. Camel-Case-Funktionen, flache Modulstruktur und Thread-Aufbau bleiben.
2. **Bestehenden Code nur ändern, wenn die Logik es erfordert** – und dann so klein wie möglich (minimaler Diff, nur die betroffenen Zeilen). Kein „nebenbei“ Verbessern.
3. **Sprache im Code ist Englisch:** Kommentare, Docstrings, Bezeichner, Log-Meldungen, Testnamen. (Docs unter `docs/` und Gespräche mit dem User bleiben Deutsch.)
4. **Viel Code-Doku:** Jede neue oder in der Logik geänderte Methode/Funktion bekommt einen ausführlichen englischen Docstring (Zweck, Parameter inkl. Einheiten wie W/A, Rückgabewert, Seiteneffekte, Hardware-/Sicherheitsrelevanz) und Inline-Kommentare, die das *Warum* erklären. Wird eine alte Methode wegen der Logik angefasst, bekommt sie dabei ebenfalls einen Docstring; unveränderte Methoden bleiben unberührt (auch ohne Doku).
5. Neue Tests: ebenfalls Englisch, mit Docstring pro Test (welches Verhalten wird abgesichert und warum).

## Clean-Code-Regeln (nur für **neuen** Code, siehe Code-Stil)
1. Neue Wallbox = neue Klasse in `src/wallbox/` von `WallboxBase`; keine Sonderfälle in `chargemanager.py`.
2. Funktionen ≤ ca. 40 Zeilen, eine Aufgabe; keine neuen globalen Zustände ohne Grund.
3. Jeder Netzwerk-/Modbus-Zugriff hat Timeout und Fehlerbehandlung; ein Fehler darf keinen Thread beenden.
4. `logging` statt `print`. Keine Geheimnisse, keine festen IPs im Code.
5. Bestehenden Stil (camelCase-Funktionen) beibehalten, keine Umbenennungs-Großaktionen.
6. Keine neuen Pakete ohne Rücksprache; Versionen in `requirements.txt` pinnen.

## Definition of Done
- [ ] Alle „Fertig, wenn“-Kriterien der Story erfüllt, je Kriterium ein Test (mit Fake, ohne Netzwerk)
- [ ] `.venv/Scripts/python -m pytest` grün (Windows; venv einmalig: `python -m venv .venv` + `.venv/Scripts/python -m pip install -r requirements-dev.txt`)
- [ ] `.venv/Scripts/python -m pylint src --errors-only` ohne neue Fehler (Baseline: 0 Fehler; `.pylintrc` blendet das Windows-Falschpositiv `time.tzset` aus)
- [ ] Diff enthält nur nötige Änderungen (keine Umformatierung/Umbenennung bestehenden Codes), alles Neue ist englisch dokumentiert
- [ ] Bei Lade-Logik: Max-Strom/Phasen/SOC-Grenzen durch Test abgedeckt
- [ ] Tester ✅, Story in `docs/requirements.md` auf ✅

## Token-Regeln
Nur lesen, was nötig ist (erst Grep/Glob). Keine Logs/DB/`data/` lesen. Berichte kurz.

## Test-Richtlinie (gegen Test-Wildwuchs)
Ziel: wenige, aussagekräftige Tests. Mehr Tests ≠ mehr Qualität (Kosten, Wartung, Laufzeit).
1. **Budget:** Pro Story höchstens ca. 2–3 neue Tests; mehr nur mit Begründung im Bericht. Keine Tests für UI Bugfixes.
2. **Ein Test darf mehrere Kriterien prüfen** und ein Kriterium darf von einem bestehenden Test abgedeckt sein. Kein Test pro Zeile, pro Getter oder pro Feld.
3. **Parametrisieren statt kopieren:** 
4. **Testpyramide:** Viele Unit-Tests (ohne DB/Client, reine Logik), mittlere Zahl Integrationstests, Neue Browser-Tests nur mit PO-Freigabe. Eine Logikprüfung nie als Integrationstest schreiben, wenn sie ohne DB geht. Die Verteilung der neuen Tests nennt der Bericht.

