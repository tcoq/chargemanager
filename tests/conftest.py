"""Shared pytest fixtures.

The production code opens its SQLite database through chargemanagercommon.getDBConnection(), which is
hard-wired to /data. The fixtures below redirect that function to a throw-away database in a temporary
directory and create the real schema with chargemanagercommon.init(), so tests exercise the real SQL.
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest

# The application modules live in src/ and import each other by plain module name.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import chargemanagercommon  # noqa: E402


class FakeDatabase:
    """Small helper around the temporary test database to set up scenarios and read results."""

    def __init__(self, path):
        self.path = path

    def _execute(self, sql, params=()):
        con = sqlite3.connect(self.path)
        try:
            cur = con.execute(sql, params)
            con.commit()
            return cur.fetchall()
        finally:
            con.close()

    def insert_modbus(self, seconds_ago, pvprod=0, available=0, soc=0, battery_power=0):
        """Insert one inverter measurement that is `seconds_ago` seconds old.

        Args:
            seconds_ago: age of the row; the controller only looks at the last 15 minutes.
            pvprod: PV production in W.
            available: free power without charging in W (availablepower_withoutcharging).
            soc: house battery state of charge in %.
            battery_power: battery power in W (negative = battery is being discharged).
        """
        self._execute(
            "INSERT INTO modbus VALUES (datetime('now', ?, 'localtime'), ?, 0, 0, 0, 0, ?, 0, 0, 0, ?, 0, ?, 0)",
            (f"-{int(seconds_ago)} seconds", pvprod, available, battery_power, soc),
        )

    def fill_modbus(self, available, soc=0, battery_power=0, pvprod=None, minutes=8):
        """Insert constant measurements (one per 30 s) covering the last `minutes` minutes."""
        for seconds in range(5, minutes * 60, 30):
            self.insert_modbus(seconds, pvprod if pvprod is not None else available, available, soc, battery_power)

    def set_wallbox(self, wallbox_id=1, connected=1, phases=1, chargingpower=0):
        """Mark a wallbox row as connected/disconnected and set its phase count."""
        self._execute(
            "UPDATE wallboxes SET connected=?, phases=?, chargingpower=? WHERE id=?",
            (connected, phases, chargingpower, wallbox_id),
        )

    def set_chargemode(self, mode):
        """Write the charge mode directly (0=disabled, 1=fast, 2=slow, 3=tracked)."""
        self._execute("UPDATE controls SET chargemode=?", (mode,))

    def controls(self):
        """Return the single controls row as a dict."""
        row = self._execute("SELECT chargemode, availablePowerRange, chargingPossible, cloudy FROM controls")[0]
        return dict(zip(("chargemode", "availablePowerRange", "chargingPossible", "cloudy"), row))

    def count(self, table):
        """Return the number of rows in `table`."""
        return self._execute(f"SELECT count(*) FROM {table}")[0][0]


@pytest.fixture
def db(tmp_path, monkeypatch):
    """A fresh, fully initialised database; getDBConnection() is redirected to it for the test."""
    path = str(tmp_path / "test_db.sqlite3")
    monkeypatch.setattr(chargemanagercommon, "getDBConnection", lambda: sqlite3.connect(path, timeout=7))
    chargemanagercommon.init()
    return FakeDatabase(path)


@pytest.fixture
def cm(db, monkeypatch):
    """The chargemanager module with default settings loaded and all runtime state reset.

    chargemanager keeps its state in module globals; they are reset here so tests do not influence each
    other (monkeypatch restores the original values afterwards).
    """
    import chargemanager

    initial_state = {
        "availablePowerRange": 0,
        "powerChangeCount": 10000,  # same start value as production: first calculation applies immediately
        "batteryProtCounter": 0,
        "batteryProtActive": False,
        "cloudyCounter": 0,
        "cloudyModeActive": False,
        "canSwitchToTracked": True,
        "_lastMode": 0,
    }
    for name, value in initial_state.items():
        monkeypatch.setattr(chargemanager, name, value)
    # settings globals are created by readSettings(); raising=False lets monkeypatch remove them again
    for name in ("HOUSE_BAT_SOC_START", "BATTERY_MAX_CONSUMPTION", "STD_DEV_THRESHOLD", "CHARGEMODE_AUTO"):
        monkeypatch.setattr(chargemanager, name, None, raising=False)
    monkeypatch.setattr(chargemanagercommon, "CHARGEMANAGER_SETTINGS_DIRTY", True)
    chargemanager.readSettings()  # defaults: start SOC 60 %, max battery consumption 2600 W, PV peak 9400 W
    return chargemanager


@pytest.fixture
def set_hour(cm, monkeypatch):
    """Returns a function that freezes chargemanager's notion of 'now' to the given hour of the day."""

    def _set(hour):
        class FixedDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 6, 21, hour, 0, 0)

        monkeypatch.setattr(cm, "datetime", FixedDatetime)

    return _set
