"""Contract tests: every wallbox controller must fully implement WallboxBase."""
import inspect

import pytest

from fakes import FakeWallbox
from wallbox.base import WallboxBase
from wallbox.kebap30controller import Kebap30Controller
from wallbox.nrgkickcontroller import NrgkickController
from wallbox.pulsarwallboxcontroller import PulsarWallboxController


@pytest.mark.parametrize("controller", [NrgkickController, PulsarWallboxController, Kebap30Controller, FakeWallbox])
def test_controller_implements_complete_interface(controller):
    """A controller with a missing abstract method could not be instantiated at runtime; catch that here."""
    assert issubclass(controller, WallboxBase)
    assert not inspect.isabstract(controller), sorted(controller.__abstractmethods__)


def test_fake_wallbox_records_set_charging_calls():
    """The fake applies a request immediately and keeps a call log for assertions in other tests."""
    box = FakeWallbox(wallbox_id=3)
    assert box.setCharging(10, True) == 200
    assert box.isCharging() is True
    assert box.getChargingLevel() == 10
    assert box.set_charging_calls == [(10, True)]


def test_fake_wallbox_offline_reports_error_and_does_not_charge():
    """An unavailable fake box returns -1 and stays idle, like the real controllers on network errors."""
    box = FakeWallbox(available=False)
    assert box.setCharging(16, True) == -1
    assert box.isCharging() is False
