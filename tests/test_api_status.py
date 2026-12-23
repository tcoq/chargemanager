"""US-2: /api/status reports the charging state for the deploy preflight."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import chargemanagercommon
from test_control_enabled import _setControlEnabled

# the exact pattern scripts/jetson/deploy.sh greps for
DEPLOY_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "jetson" / "deploy.sh"
CHARGING_PATTERN = r'"charging": *true'


@pytest.fixture
def client(db):
    """Flask test client with authentication disabled and one inverter measurement."""
    import frontend

    db.insert_modbus(5, pvprod=1000, soc=50)
    chargemanagercommon.FRONTEND_SETTINGS_DIRTY = True
    return frontend.server.test_client()


def _poll(db, wallboxId, ischarging, secondsAgo=2):
    """Write a wallbox row like saveWallboxData() does (timezone-aware timestamp as text)."""
    timestamp = datetime.now(timezone(timedelta(hours=1))) - timedelta(seconds=secondsAgo)
    db._execute("UPDATE wallboxes SET timestamp=?, ischarging=? WHERE id=?",
                (str(timestamp), ischarging, wallboxId))


def _pollAll(db, secondsAgo=2):
    """Write a fresh, idle row for all three wallboxes."""
    for wallboxId in (1, 2, 3):
        _poll(db, wallboxId, 0, secondsAgo)


def test_status_reports_charging_and_chargemode(db, client):
    """A charging box yields charging=true in the format deploy.sh greps for, plus the charge mode."""
    _pollAll(db)
    _poll(db, 3, 1)
    db.set_chargemode(2)

    response = client.get("/api/status")

    assert response.get_json() == {"pvprod": 1000, "soc": 50, "charging": True, "chargemode": 2}
    assert CHARGING_PATTERN in DEPLOY_SCRIPT.read_text(encoding="utf-8")
    assert re.search(CHARGING_PATTERN, response.get_data(as_text=True))


def test_status_reports_not_charging_only_with_fresh_rows(db, client):
    """charging=false is a real boolean when every box was polled recently and none charges."""
    _pollAll(db)

    assert client.get("/api/status").get_json()["charging"] is False


@pytest.mark.parametrize("secondsAgo", [600, -600])
def test_status_omits_charging_for_outdated_row(db, client, secondsAgo):
    """One stale (or future) row makes the state unknown; deploy.sh must not read it as idle."""
    _pollAll(db)
    _poll(db, 2, 0, secondsAgo)

    data = client.get("/api/status").get_json()

    assert "charging" not in data
    assert data["chargemode"] == 0


def test_status_omits_charging_before_first_poll(db, client):
    """The initial rows (timestamp 0) carry no information."""
    assert "charging" not in client.get("/api/status").get_json()


def test_status_reports_fresh_charging_despite_stale_row(db, client):
    """A proven running session is reported even if another row is outdated."""
    _pollAll(db, secondsAgo=600)
    _poll(db, 1, 1)

    assert client.get("/api/status").get_json()["charging"] is True


def test_status_omits_charging_when_control_disabled(db, client):
    """With the control off the rows are reset to idle although a session may still run."""
    _pollAll(db)
    _setControlEnabled(db, 0)

    assert "charging" not in client.get("/api/status").get_json()


def test_status_omits_charging_when_wallboxes_unreadable(db, client):
    """A database error on the wallbox table must not turn into charging=false."""
    db._execute("DROP TABLE wallboxes")

    response = client.get("/api/status")

    assert response.status_code == 200
    assert "charging" not in response.get_json()


@pytest.mark.parametrize("sql,code", [("DELETE FROM modbus", 404), ("DROP TABLE modbus", 500)])
def test_status_keeps_charging_without_inverter_data(db, client, sql, code):
    """Missing inverter data keeps the old error code but still reports the running session."""
    _pollAll(db)
    _poll(db, 1, 1)
    db._execute(sql)

    response = client.get("/api/status")

    assert response.status_code == code
    assert re.search(CHARGING_PATTERN, response.get_data(as_text=True))


def test_status_stays_protected_by_secret(db, client, monkeypatch):
    """With authentication enabled a request without secret gets 403 and no charging data."""
    import frontend

    monkeypatch.setattr(frontend, "checkAuth", lambda request: -1)

    response = client.get("/api/status")

    assert response.status_code == 403
    assert "charging" not in response.get_data(as_text=True)
