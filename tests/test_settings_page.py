"""Tests for the settings page layout (US-7): cards, toggles, field names and the stylesheet link."""

import re
from pathlib import Path

from jinja2 import FileSystemLoader

import chargemanagercommon

FLAG_FIELDS = ["plugEnabled", "allowPlugUseBattery", "controlEnabled", "authenticationenabled", "chargemodeauto"]


def _client(db, monkeypatch, tmp_path):
    """Return a Flask test client whose Jinja loader points at the repository templates."""
    import frontend

    templates = Path(__file__).resolve().parent.parent / "templates"
    monkeypatch.setattr(frontend.server.jinja_env, "loader", FileSystemLoader(str(templates)))
    # renderForm reads the hard-wired /data/logs.log; serve a fake log instead (no real data access)
    fakeLog = tmp_path / "logs.log"
    fakeLog.write_text("log line")
    realOpen = open
    monkeypatch.setattr(frontend, "open", lambda path, mode="r": realOpen(fakeLog, mode), raising=False)
    return frontend.server.test_client()


def _settingsHtml(db, monkeypatch, tmp_path):
    """Render GET /settings and return the HTML text."""
    return _client(db, monkeypatch, tmp_path).get("/settings").get_data(as_text=True)


def test_all_saveform_fields_present(db, monkeypatch, tmp_path):
    """Every setting the POST handler reads still exists as a form field with the same name and id."""
    html = _settingsHtml(db, monkeypatch, tmp_path)
    for key in chargemanagercommon.getSettings():
        assert f'name="{key}"' in html, key
        assert f'id="{key}"' in html, key


def test_flag_fields_are_number_inputs_with_toggle(db, monkeypatch, tmp_path):
    """0/1 fields stay type=number (submit source, validateForm) and get a name-less checkbox toggle."""
    html = _settingsHtml(db, monkeypatch, tmp_path)
    for key in FLAG_FIELDS:
        assert re.search(rf'<input type="number"[^>]*id="{key}" name="{key}"', html), key
        assert f'data-target="{key}"' in html, key
    checkboxes = re.findall(r'<input type="checkbox"[^>]*>', html)
    assert len(checkboxes) == len(FLAG_FIELDS)
    assert all("name=" not in box for box in checkboxes)


def test_wallbox_cards_come_first_and_log_is_last(db, monkeypatch, tmp_path):
    """Wallbox cards precede the other cards in the HTML; the log sits after the form."""
    html = _settingsHtml(db, monkeypatch, tmp_path)
    # Headings may carry a color class (<h3 class="s-green">), so match the tag loosely
    order = [re.search(rf"<h3[^>]*>{re.escape(title)}</h3>", html).start() for title in
             ["WALLBOXES", "NRGKICK", "PULSAR WALLBOX", "KEBA P30 WALLBOX", "PV TRACKING", "SOLAREDGE", "WEB", "LOG"]]
    assert order == sorted(order)
    assert html.index("</form>") < html.index("<textarea")


def test_stylesheet_link_is_well_formed(db, monkeypatch, tmp_path):
    """The style.css link no longer has the doubled quote and the page keeps chargingphases."""
    html = _settingsHtml(db, monkeypatch, tmp_path)
    assert "}}\"\"" not in html
    assert "css/style.css\" rel=\"stylesheet\"" in html
    assert 'name="chargingphases"' in html
