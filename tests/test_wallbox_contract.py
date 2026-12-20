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
