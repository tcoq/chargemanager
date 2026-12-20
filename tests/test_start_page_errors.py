"""US-11: a failing chart query must not turn the start page into an HTTP 500."""
import json
import re

from test_control_enabled import _prepareFrontend


def test_start_page_survives_failing_chart_query(db, monkeypatch):
    """GET / answers 200 with an empty chart array when the chart query raises (it used to raise NameError)."""
    _frontend, client = _prepareFrontend(db, monkeypatch)
    # the chart query joins 'chargelog'; the rest of the start page does not read it, so dropping the
    # table makes only the chart query fail
    db._execute("DROP TABLE chargelog")

    response = client.get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    match = re.search(r"JSON\.parse\((\".*?\")\)", html)
    assert match is not None
    assert json.loads(json.loads(match.group(1))) == []
