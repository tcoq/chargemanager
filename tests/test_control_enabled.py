"""US-6: the 'controlEnabled' switch must take all wallboxes out of the control loop.

No test talks to a real device: wallbox controllers are replaced by FakeWallbox, time.sleep is replaced
so the endless main loops end after a defined number of cycles, and the database is the temp database
from conftest.
"""
import sqlite3
import time
import types
from pathlib import Path

import pytest
from jinja2 import FileSystemLoader

import chargemanagercommon
from fakes import FakeWallbox


def _setControlEnabled(db, value):
    """Write the setting directly and flag it dirty, like frontend.saveForm does."""
    db._execute("UPDATE settings SET controlEnabled=?", (value,))
    chargemanagercommon.WALLBOXMANAGER_SETTINGS_DIRTY = True
    chargemanagercommon.CHARGEMANAGER_SETTINGS_DIRTY = True


@pytest.fixture
def wm(db, monkeypatch):
    """wallboxmanager with three FakeWallbox objects instead of the real controllers.

    Returns (module, boxes, runLoop). runLoop(onCycleSleep) runs main(); the 4 s end-of-cycle sleep calls
    onCycleSleep(n) with n = 1, 2, ...; the 13 s retry waits are ignored. main() ends when onCycleSleep
    raises KeyboardInterrupt.
    """
    # time.tzset does not exist on Windows but wallboxmanager calls it on import
    monkeypatch.setattr(time, "tzset", lambda: None, raising=False)
    import wallboxmanager

    boxes = [FakeWallbox(1), FakeWallbox(2), FakeWallbox(3)]
    monkeypatch.setattr(wallboxmanager.nrgkickcontroller, "NrgkickController", lambda: boxes[0])
    monkeypatch.setattr(wallboxmanager.pulsarwallboxcontroller, "PulsarWallboxController", lambda: boxes[1])
    monkeypatch.setattr(wallboxmanager.kebap30controller, "Kebap30Controller", lambda: boxes[2])
    monkeypatch.setattr(chargemanagercommon, "WALLBOXMANAGER_SETTINGS_DIRTY", True)

    def runLoop(onCycleSleep):
        cycles = {"n": 0}

        def fakeSleep(seconds):
            if seconds == wallboxmanager.READ_WRITE_INTERVAL_SEC:
                cycles["n"] += 1
                onCycleSleep(cycles["n"])

        monkeypatch.setattr(wallboxmanager.time, "sleep", fakeSleep)
        wallboxmanager.main()

    return wallboxmanager, boxes, runLoop


def _stopAfter(cycles):
    """Return a cycle hook that ends main() after the given number of cycles."""

    def hook(n):
        if n >= cycles:
            raise KeyboardInterrupt

    return hook


def test_control_disabled_never_touches_wallboxes(db, wm):
    """With controlEnabled=0 no box is polled or commanded and the charge mode stays untouched."""
    _wm, boxes, runLoop = wm
    db.set_chargemode(2)
    db.set_wallbox(1, connected=1)
    _setControlEnabled(db, 0)

    runLoop(_stopAfter(3))

    for box in boxes:
        assert box.read_data_calls == 0
        assert box.set_charging_calls == []
    assert db.controls()["chargemode"] == 2
    assert db.count("chargelog") == 0  # no consolidated log entries for ignored wallboxes


def test_control_enabled_behaves_as_before(db, wm):
    """With controlEnabled=1 the manager still polls the boxes and starts charging in slow mode."""
    _wm, boxes, runLoop = wm
    db.set_chargemode(2)
    _setControlEnabled(db, 1)

    runLoop(_stopAfter(1))

    assert boxes[0].read_data_calls > 0
    assert boxes[0].set_charging_calls == [(6, True)]


def test_switching_off_does_not_stop_running_charge(db, wm):
    """Switching 1 -> 0 hands the box over: no stop command, state reset, DB rows cleared."""
    _wm, boxes, runLoop = wm
    db.set_chargemode(2)
    db.set_wallbox(1, connected=1, chargingpower=1400)
    boxes[0].setCharging(6, True)  # a session is already running
    boxes[0].set_charging_calls.clear()
    boxes[0].setActiveChargingSession(True)
    boxes[1].set_locked(True)
    reads_before_switch = {}

    def hook(n):
        if n == 1:  # first (enabled) cycle is over -> user switches the control off
            reads_before_switch["n"] = [b.read_data_calls for b in boxes]
            _setControlEnabled(db, 0)
        elif n == 3:
            raise KeyboardInterrupt

    runLoop(hook)

    for box in boxes:
        assert (6, False) not in box.set_charging_calls
        assert box.set_charging_calls == []
        assert not box.isActiveChargingSession()
        assert box.is_locked() == 0
        assert box.getRetryCount() == 0
    # after the switch no further polling happened
    assert [b.read_data_calls for b in boxes] == reads_before_switch["n"]
    assert boxes[0].isCharging()  # the running charge was not stopped
    assert chargemanagercommon.isAnyWallboxConnected() == 0
    assert db.controls()["chargemode"] == 2  # charge mode in controls is not changed


def test_switch_off_during_retry_wait_stops_commands(db, wm):
    """If the switch is turned off while the manager waits in the retry loop, no further command is sent."""
    wallboxmanager, boxes, runLoop = wm
    db.set_chargemode(2)
    original = wallboxmanager.time

    def fakeSleep(seconds):
        if seconds == 13:  # the user flips the switch during the first retry wait
            _setControlEnabled(db, 0)
        elif seconds == wallboxmanager.READ_WRITE_INTERVAL_SEC:
            raise KeyboardInterrupt

    wallboxmanager.time = types.SimpleNamespace(sleep=fakeSleep, tzset=lambda: None)
    try:
        wallboxmanager.main()
    finally:
        wallboxmanager.time = original

    assert boxes[0].set_charging_calls == [(6, True)]  # only the first command, before the switch
    assert boxes[0].read_data_calls == 1  # only the initial poll, none after the switch
    assert db.controls()["chargemode"] == 2  # no automatic fall back to DISABLED


def test_switch_off_in_the_middle_of_a_cycle_stops_remaining_devices(db, wm):
    """Switching to 0 right after the first box was polled: no further poll, no mode change, no chargelog."""
    _wm, boxes, runLoop = wm
    db.set_chargemode(2)
    # all boxes are offline; the later two are one poll away from the 'system DISABLED' fallback
    for box in boxes:
        box._available = False
    boxes[1].setRetryCount(2)
    boxes[2].setRetryCount(2)
    originalRead = boxes[0].readData

    def readThenSwitchOff():
        data = originalRead()
        _setControlEnabled(db, 0)  # the user flips the switch during the cycle
        return data

    boxes[0].readData = readThenSwitchOff

    runLoop(_stopAfter(2))

    assert boxes[0].read_data_calls == 1  # only the poll that was already running
    assert boxes[1].read_data_calls == 0 and boxes[2].read_data_calls == 0
    assert boxes[0].set_charging_calls == []  # no command after the switch
    assert db.controls()["chargemode"] == 2  # offline fallback to DISABLED did not run
    assert db.count("chargelog") == 0  # the aborted cycle writes no entry


def test_switch_off_during_read_data_blocks_offline_fallback(db, wm):
    """Switching to 0 while the poll of a box on its 3rd offline attempt runs: no DISABLED fallback."""
    _wm, boxes, runLoop = wm
    db.set_chargemode(2)
    boxes[0]._available = False
    boxes[0].setRetryCount(2)  # the next failed poll would be the 3rd one and set the mode to DISABLED
    originalRead = boxes[0].readData

    def readThenSwitchOff():
        data = originalRead()
        _setControlEnabled(db, 0)  # the user flips the switch while readData is running
        return data

    boxes[0].readData = readThenSwitchOff

    runLoop(_stopAfter(2))

    assert db.controls()["chargemode"] == 2  # no setChargemode(DISABLED) after the switch
    assert boxes[0].set_charging_calls == []
    assert boxes[0].read_data_calls == 1


def test_migration_adds_column_with_default_one(tmp_path, monkeypatch):
    """An old settings table without controlEnabled gets the column with value 1 on startup."""
    path = str(tmp_path / "old.sqlite3")
    monkeypatch.setattr(chargemanagercommon, "getDBConnection", lambda: sqlite3.connect(path, timeout=7))
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE settings (seip TEXT NOT NULL, seport integer NOT NULL)")
    con.execute("INSERT INTO settings VALUES ('1.2.3.4', 1502)")
    con.commit()
    con.close()

    chargemanagercommon.initSettingsTable()
    chargemanagercommon.initSettingsTable()  # second start must not fail (column already there)

    settings = chargemanagercommon.getSettings()
    assert settings["controlEnabled"] == 1
    assert settings["seip"] == "1.2.3.4"
    assert chargemanagercommon.isControlEnabled() == 1


def test_fresh_database_defaults_to_enabled(db):
    """A new installation starts with the control switched on."""
    assert chargemanagercommon.getSettings()["controlEnabled"] == 1
    assert chargemanagercommon.isControlEnabled() == 1


def test_is_control_enabled_falls_back_to_on(monkeypatch):
    """Unreadable settings or a missing key must never switch the control off."""
    monkeypatch.setattr(chargemanagercommon, "getSettings", lambda: {})
    assert chargemanagercommon.isControlEnabled() == 1
    monkeypatch.setattr(chargemanagercommon, "getSettings", lambda: {"controlEnabled": 0})
    assert chargemanagercommon.isControlEnabled() == 0
    monkeypatch.setattr(chargemanagercommon, "getSettings", lambda: {"controlEnabled": "x"})
    assert chargemanagercommon.isControlEnabled() == 1


def _runChargemanagerOnce(cm, monkeypatch):
    """Run chargemanager.main() for exactly one work cycle (the second sleep ends it)."""
    calls = {"n": 0}

    def fakeSleep(seconds):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise KeyboardInterrupt

    monkeypatch.setenv("TZ", "Europe/Berlin")
    monkeypatch.setattr(cm, "time", types.SimpleNamespace(sleep=fakeSleep, tzset=lambda: None, perf_counter=time.perf_counter))
    cm.main()


def test_chargemanager_skips_strategy_when_disabled(db, cm, monkeypatch):
    """chargemanager must not calculate the strategy (and not write controls) while the control is off."""
    db.set_wallbox(1, connected=1, phases=1)
    db.set_chargemode(2)
    db.fill_modbus(available=5000, soc=80)
    _setControlEnabled(db, 0)
    before = db.controls()

    _runChargemanagerOnce(cm, monkeypatch)

    assert db.controls() == before


def test_chargemanager_runs_strategy_when_enabled(db, cm, monkeypatch):
    """With controlEnabled=1 the strategy is calculated as before (the same scenario writes controls)."""
    db.set_wallbox(1, connected=1, phases=1)
    db.set_chargemode(2)
    db.fill_modbus(available=5000, soc=80)
    _setControlEnabled(db, 1)
    before = db.controls()

    _runChargemanagerOnce(cm, monkeypatch)

    assert db.controls() != before


def _prepareFrontend(db, monkeypatch):
    """Fill the tables the start page needs and return the Flask test client.

    The templates live in the repository root (in the Docker image they are copied next to the code), so
    the Jinja loader is pointed there for the test.
    """
    import frontend

    templates = Path(__file__).resolve().parent.parent / "templates"
    monkeypatch.setattr(frontend.server.jinja_env, "loader", FileSystemLoader(str(templates)))
    db.insert_modbus(5, pvprod=1000)
    chargemanagercommon.FRONTEND_SETTINGS_DIRTY = True
    return frontend, frontend.server.test_client()


def test_start_page_shows_disabled_text(db, monkeypatch):
    """The start page gets controlEnabled=0 and contains the message that replaces 'Offline'."""
    _frontend, client = _prepareFrontend(db, monkeypatch)
    _setControlEnabled(db, 0)

    html = client.get("/").get_data(as_text=True)

    assert "var controlEnabled = 0" in html
    assert "Ladesteuerung ist in den Einstellungen deaktiviert" in html


def test_start_page_enabled_flag(db, monkeypatch):
    """With the control on the page is rendered with controlEnabled=1 (normal buttons)."""
    _frontend, client = _prepareFrontend(db, monkeypatch)

    html = client.get("/").get_data(as_text=True)

    assert "var controlEnabled = 1" in html


def test_settings_form_saves_switch(db, monkeypatch):
    """POST /settings stores 0/1, ignores invalid values (fall back to 1) and marks the manager dirty."""
    _frontend, client = _prepareFrontend(db, monkeypatch)
    form = {key: str(value) for key, value in chargemanagercommon.getSettings().items()}

    chargemanagercommon.WALLBOXMANAGER_SETTINGS_DIRTY = False
    response = client.post("/settings", data={**form, "controlEnabled": "0"})
    assert chargemanagercommon.getSettings()["controlEnabled"] == 0
    assert chargemanagercommon.WALLBOXMANAGER_SETTINGS_DIRTY is True
    html = response.get_data(as_text=True)
    assert "WALLBOXES" in html and "Control enabled" in html

    client.post("/settings", data={**form, "controlEnabled": "7"})
    assert chargemanagercommon.getSettings()["controlEnabled"] == 1


def test_db_error_keeps_dirty_flag_so_switch_off_is_not_lost(db, wm, monkeypatch):
    """An unreadable settings table must not clear the dirty flag; the switch at 0 applies next cycle."""
    wallboxmanager, boxes, runLoop = wm
    db.set_chargemode(2)
    _setControlEnabled(db, 0)
    realGetSettings = chargemanagercommon.getSettings
    monkeypatch.setattr(chargemanagercommon, "getSettings", lambda: {})  # transient DB error

    assert wallboxmanager.refreshControlEnabled(1) == 1
    assert chargemanagercommon.WALLBOXMANAGER_SETTINGS_DIRTY is True

    monkeypatch.setattr(chargemanagercommon, "getSettings", realGetSettings)  # DB readable again
    runLoop(_stopAfter(2))

    for box in boxes:
        assert box.read_data_calls == 0
        assert box.set_charging_calls == []


def test_start_page_chart_is_inline_svg(db, monkeypatch):
    """US-10: the start page draws its chart as inline SVG with a gradient and no Google Charts loader."""
    _frontend, client = _prepareFrontend(db, monkeypatch)

    html = client.get("/").get_data(as_text=True)

    assert 'id="gPv"' in html or "linearGradient" in html
    assert "gstatic.com/charts" not in html
    assert "google.charts" not in html
