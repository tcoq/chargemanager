"""US-16: winter default charge mode FAST for a vehicle that starts charging on its own.

No test talks to a real device or to the network: the database is the temp database from conftest and
the wallboxes are FakeWallbox objects.
"""
import logging
import sqlite3
import time
from datetime import date, datetime
from pathlib import Path

import pytest
from jinja2 import FileSystemLoader

import chargemanagercommon
from fakes import FakeWallbox

FAST = chargemanagercommon.FAST_MODE
SLOW = chargemanagercommon.SLOW_MODE
WINTER_DAY = date(2026, 12, 23)
REFUSED = "not switching to FAST"


def _setWindow(db, start, end):
    """Store the winter window (DD.MM strings) directly in the settings table."""
    db._execute("UPDATE settings SET winterFastFrom=?, winterFastTo=?", (start, end))


@pytest.mark.parametrize("today, expected", [
    (date(2026, 11, 9), SLOW),
    (date(2026, 11, 10), FAST),
    (date(2026, 12, 31), FAST),
    (date(2027, 1, 1), FAST),
    (date(2027, 2, 10), FAST),
    (date(2027, 2, 11), SLOW),
])
def test_default_window_borders(db, today, expected):
    """The preset window 10.11 - 10.02 includes both ends and spans the turn of the year."""
    db.insert_modbus(5, soc=5)

    assert chargemanagercommon.getDefaultChargemode(today) == expected


@pytest.mark.parametrize("today, expected", [
    (date(2026, 2, 28), SLOW),
    (date(2026, 3, 1), FAST),
    (date(2026, 3, 31), FAST),
    (date(2026, 4, 1), SLOW),
])
def test_window_within_one_year(db, today, expected):
    """A window that does not span the turn of the year is not inverted."""
    db.insert_modbus(5, soc=5)
    _setWindow(db, "01.03", "31.03")

    assert chargemanagercommon.getDefaultChargemode(today) == expected


@pytest.mark.parametrize("start, end", [
    ("", ""), ("10.11", ""), ("", "10.02"), ("31.02", "10.02"), ("10.13", "10.02"),
    ("2026-11-10", "10.02"), ("abc", "def"), (1011, 1002),
])
def test_empty_or_invalid_window_is_slow(db, start, end):
    """Both fields empty switches the feature off; any unusable value must never enable FAST."""
    db.insert_modbus(5, soc=5)
    _setWindow(db, start, end)

    assert chargemanagercommon.getDefaultChargemode(WINTER_DAY) == SLOW


def test_unreadable_settings_are_slow(db, monkeypatch):
    """getSettings() returns an empty dict on a database error; the default is then SLOW."""
    db.insert_modbus(5, soc=5)
    monkeypatch.setattr(chargemanagercommon, "getSettings", lambda: {})

    assert chargemanagercommon.getDefaultChargemode(WINTER_DAY) == SLOW


@pytest.mark.parametrize("soc, expected", [
    (0, FAST), (19, FAST), (19.9, FAST), (20, SLOW), (80, SLOW), (-1, SLOW), (101, SLOW),
    (-3.4e38, SLOW), ("n/a", SLOW),
])
def test_house_battery_soc_limit(db, soc, expected):
    """FAST only below 20 % SOC; implausible values count as unknown and yield SLOW."""
    db.insert_modbus(5, soc=soc)

    assert chargemanagercommon.getDefaultChargemode(WINTER_DAY) == expected


@pytest.mark.parametrize("secondsAgo", [None, 5 * 60])
def test_missing_or_stale_soc_is_slow(db, secondsAgo):
    """Without a measurement of the last 4 minutes the SOC is unknown, not 0."""
    if secondsAgo is not None:
        db.insert_modbus(secondsAgo, soc=5)

    assert chargemanagercommon.getHouseBatterySoc()[0] is None
    assert chargemanagercommon.getDefaultChargemode(WINTER_DAY) == SLOW


def test_highest_recent_soc_counts(db):
    """A single low reading must not enable FAST (same max() as the charging strategy)."""
    db.insert_modbus(60, soc=45)
    db.insert_modbus(5, soc=0)

    assert chargemanagercommon.getDefaultChargemode(WINTER_DAY) == SLOW


def test_unreadable_soc_is_slow(db, caplog):
    """A failing SOC query (table gone) yields SLOW with an explanation instead of an exception."""
    db._execute("DROP TABLE modbus")

    with caplog.at_level(logging.INFO, logger="chargemanagercommon"):
        assert chargemanagercommon.getDefaultChargemode(WINTER_DAY) == SLOW

    assert "house battery SOC unknown, database cannot be read" in caplog.text


@pytest.mark.parametrize("secondsAgo, soc, explanation", [
    (5, 20, "house battery SOC 20.0 % is not below 20 %"),
    (5 * 60, 5, "SOC unknown, no measurement in the last 4 minutes (missing or stale)"),
    (5, 101, "SOC unknown, implausible measurement (min=101.0, max=101.0)"),
])
def test_refused_fast_is_explained_in_the_log(db, caplog, secondsAgo, soc, explanation):
    """Inside the window the owner gets an INFO line saying why FAST was not selected."""
    db.insert_modbus(secondsAgo, soc=soc)

    with caplog.at_level(logging.INFO, logger="chargemanagercommon"):
        chargemanagercommon.getDefaultChargemode(WINTER_DAY)

    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert len(messages) == 1
    assert REFUSED in messages[0] and explanation in messages[0] and "20 %" in messages[0]


def test_no_explanation_outside_the_window(db, caplog):
    """Outside the window SLOW is the normal default, so nothing is logged about FAST."""
    db.insert_modbus(5, soc=80)

    with caplog.at_level(logging.INFO, logger="chargemanagercommon"):
        chargemanagercommon.getDefaultChargemode(date(2026, 7, 1))

    assert REFUSED not in caplog.text


def test_migration_adds_window_columns(tmp_path, monkeypatch):
    """An old settings table gets the preset window; a second start keeps the user's values."""
    path = str(tmp_path / "old.sqlite3")
    monkeypatch.setattr(chargemanagercommon, "getDBConnection", lambda: sqlite3.connect(path, timeout=7))
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE settings (seip TEXT NOT NULL)")
    con.execute("INSERT INTO settings VALUES ('1.2.3.4')")
    con.commit()
    con.close()

    chargemanagercommon.initSettingsTable()
    settings = chargemanagercommon.getSettings()
    assert (settings["winterFastFrom"], settings["winterFastTo"]) == ("10.11", "10.02")

    chargemanagercommon.saveSettings({"winterFastFrom": "", "winterFastTo": ""})
    chargemanagercommon.initSettingsTable()
    settings = chargemanagercommon.getSettings()
    assert (settings["winterFastFrom"], settings["winterFastTo"]) == ("", "")


def test_settings_form_saves_window(db, monkeypatch):
    """The page shows the values, a POST stores them at once, a form without the fields keeps them."""
    import frontend

    templates = Path(__file__).resolve().parent.parent / "templates"
    monkeypatch.setattr(frontend.server.jinja_env, "loader", FileSystemLoader(str(templates)))
    client = frontend.server.test_client()
    form = {key: str(value) for key, value in chargemanagercommon.getSettings().items()}

    html = client.post("/settings", data={**form, "winterFastFrom": " 01.12 ", "winterFastTo": "15.01"}
                       ).get_data(as_text=True)
    assert 'name="winterFastFrom" value="01.12"' in html
    assert 'name="winterFastTo" value="15.01"' in html

    del form["winterFastFrom"], form["winterFastTo"]
    client.post("/settings", data=form)
    settings = chargemanagercommon.getSettings()
    assert (settings["winterFastFrom"], settings["winterFastTo"]) == ("01.12", "15.01")


@pytest.fixture
def manager(db, monkeypatch):
    """wallboxmanager with fake boxes on a winter day; box 1 already charges on its own.

    Returns (box, run): run(onCycle) executes main() for two cycles and calls onCycle after the first.
    """
    # time.tzset does not exist on Windows but wallboxmanager calls it on import
    monkeypatch.setattr(time, "tzset", lambda: None, raising=False)
    import wallboxmanager

    class WinterDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            """Return a fixed winter evening so the window check does not depend on the real date."""
            return datetime(2026, 12, 23, 18, 0, 0)

    boxes = [FakeWallbox(1), FakeWallbox(2, available=False), FakeWallbox(3, available=False)]
    monkeypatch.setattr(wallboxmanager, "datetime", WinterDatetime)
    monkeypatch.setattr(wallboxmanager.nrgkickcontroller, "NrgkickController", lambda: boxes[0])
    monkeypatch.setattr(wallboxmanager.pulsarwallboxcontroller, "PulsarWallboxController", lambda: boxes[1])
    monkeypatch.setattr(wallboxmanager.kebap30controller, "Kebap30Controller", lambda: boxes[2])
    monkeypatch.setattr(chargemanagercommon, "WALLBOXMANAGER_SETTINGS_DIRTY", True)
    boxes[0].setCharging(6, True)
    boxes[0].set_charging_calls.clear()

    def run(onCycle=lambda: None):
        cycles = {"n": 0}

        def fakeSleep(seconds):
            """Count manager cycles and stop the endless loop after the second one."""
            if seconds == wallboxmanager.READ_WRITE_INTERVAL_SEC:
                cycles["n"] += 1
                if cycles["n"] >= 2:
                    raise KeyboardInterrupt
                onCycle()

        monkeypatch.setattr(wallboxmanager.time, "sleep", fakeSleep)
        wallboxmanager.main()

    return boxes[0], run


def test_own_start_switches_to_fast_with_15a(db, manager):
    """DISABLED plus a self-started charge in winter with an empty house battery gives FAST at 15 A."""
    box, run = manager
    db.insert_modbus(5, soc=19)

    run()

    assert db.controls()["chargemode"] == FAST
    assert box.set_charging_calls == [(15, True)]


def test_own_start_switches_to_slow_at_20_percent(db, manager):
    """At 20 % SOC the previous behaviour applies: SLOW at 6 A."""
    box, run = manager
    db.insert_modbus(5, soc=20)

    run()

    assert db.controls()["chargemode"] == SLOW
    assert box.getChargingLevel() == 6
    assert box.set_charging_calls == []


def test_no_later_switch_when_battery_runs_empty(db, manager):
    """The SOC is only checked at the start; a SLOW session is not raised to FAST afterwards."""
    box, run = manager
    db.insert_modbus(60, soc=50)

    def emptyBattery():
        """Drop the SOC below the limit after the charge has already started."""
        db._execute("DELETE FROM modbus")
        db.insert_modbus(5, soc=5)

    run(emptyBattery)

    assert db.controls()["chargemode"] == SLOW
    assert box.set_charging_calls == []


@pytest.mark.parametrize("selected", [SLOW, chargemanagercommon.TRACKED_MODE, chargemanagercommon.FAST_MODE])
def test_selected_mode_is_not_overwritten(db, manager, selected):
    """A mode chosen before plugging in stays, although winter conditions are met."""
    box, run = manager
    db.insert_modbus(5, soc=5)
    db.set_chargemode(selected)

    run()

    assert db.controls()["chargemode"] == selected
    # 15 A is the FAST current: it may only show up if the user selected FAST
    assert ((15, True) in box.set_charging_calls) == (selected == chargemanagercommon.FAST_MODE)


def test_mode_selected_during_poll_wins(db, manager):
    """A choice made while the boxes are polled (mode was DISABLED at cycle start) is kept."""
    box, run = manager
    db.insert_modbus(5, soc=5)
    originalRead = box.readData

    def readThenSelectSlow():
        """Simulate a user choosing SLOW while the wallboxes are being polled."""
        db.set_chargemode(SLOW)
        return originalRead()

    box.readData = readThenSelectSlow

    run()

    assert db.controls()["chargemode"] == SLOW
    assert box.set_charging_calls == []
