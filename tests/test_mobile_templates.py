"""Smoke tests for the mobile layout of the web templates (US-5).

These tests read the template and stylesheet files as text. They do not import the Flask app, so no
hardware, database or network is involved. They guard the three things that make the page usable on
a phone: the viewport meta tag, the mobile media query and the smaller chart size on narrow screens.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
STYLE = ROOT / "static" / "css" / "style.css"

VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'


@pytest.mark.parametrize("template", ["index.html", "settings.html"])
def test_template_has_viewport_meta(template):
    """Without a viewport tag iOS Safari renders the page at ~980px and scales it down, so text looks tiny."""
    text = (TEMPLATES / template).read_text(encoding="utf-8")
    assert VIEWPORT in text


def test_stylesheet_has_mobile_media_query():
    """The mobile overrides must live in a max-width media query so the desktop layout stays unchanged."""
    css = STYLE.read_text(encoding="utf-8")
    assert "@media (max-width: 768px)" in css


def test_stylesheet_mobile_block_sets_readable_body_font():
    """The mobile body font must be set inside the media query, not only in the desktop rule."""
    css = STYLE.read_text(encoding="utf-8")
    media_block = css[css.index("@media (max-width: 768px)"):]
    assert "font-size: 20px;" in media_block.split("}", 1)[0] + media_block.split("}", 1)[1].split("}", 1)[0]


def test_chart_uses_smaller_size_on_phones():
    """The chart must shrink below 600px, otherwise the 500px / 30px desktop values overflow a phone screen."""
    index = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    assert "window.innerWidth < 600" in index
    assert "isMobile ? 420 : 500" in index
    assert "isMobile ? 14 : 30" in index
    assert "chartArea: isMobile ? { left: 48" in index


def test_phone_layout_hides_spacer_breaks_only_on_index():
    """The spacer <br> tags are hidden on phones via the .phone-tight wrapper, so other pages keep their spacing."""
    index = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    css = STYLE.read_text(encoding="utf-8")
    assert '<center class="phone-tight">' in index
    assert ".phone-tight br" in css


def test_statistics_block_uses_larger_text_class():
    """The statistics below the chart must be wrapped in the .stats class, which the mobile media query enlarges."""
    index = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    css = STYLE.read_text(encoding="utf-8")
    assert '<div class="stats">' in index
    assert ".stats {" in css[css.index("@media (max-width: 768px)"):]
