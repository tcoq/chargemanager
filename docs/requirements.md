# User Stories

## Vorlage
```
### US-<Nr>: <Titel>   [offen | in Arbeit | ✅ fertig]
**Als** Nutzer **möchte ich** <was>, **damit** <warum>.

**Fertig, wenn:**
- [ ] <prüfbares Kriterium>
```

## Stories

### US-1: Testfundament   [offen]
**Als** Entwickler **möchte ich** automatische Tests ohne Hardware, **damit** Agenten Änderungen sicher prüfen können.

**Fertig, wenn:**
- [ ] `tests/*.py` (Hardware-Skripte) liegen in `tests/manual/`.
- [ ] `requirements-dev.txt` mit pytest/pylint existiert; `python -m pytest tests` läuft lokal.
- [ ] Es gibt eine `FakeWallbox` (von `WallboxBase`) und Tests für die Strategien slow/fast/tracked.

### US-2: Ladestatus in /api/status   [offen]
**Als** Deploy-Agent **möchte ich** sehen, ob gerade geladen wird, **damit** ich keinen Ladevorgang unterbreche.

**Fertig, wenn:**
- [ ] `/api/status` liefert zusätzlich `charging` (bool) und `chargemode`.
- [ ] `scripts/jetson/deploy.sh` wertet das Feld im Preflight aus.
