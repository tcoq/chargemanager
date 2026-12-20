"""Test doubles for hardware. No test may talk to a real wallbox, inverter or smart plug."""
from wallbox.base import WallboxBase


class FakeWallbox(WallboxBase):
    """In-memory wallbox that implements the complete WallboxBase contract.

    It records every setCharging() call so tests can assert *what* the control logic asked the
    hardware to do (current in A, start/stop) without any network access.
    """

    def __init__(self, wallbox_id=1, available=True):
        """Create a fake wallbox.

        Args:
            wallbox_id: id returned by getID() (1 = NRGkick, 2 = Pulsar, 3 = KEBA in the real system).
            available: value returned by isAvailable() (simulates an offline box when False).
        """
        self._id = wallbox_id
        self._available = available
        self._charging = False
        self._level = 6
        self._retry_count = 0
        self._active_session = False
        self._locked = 0
        # number of readData() calls, to prove that a box is not polled while the control is switched off
        self.read_data_calls = 0
        # list of (current_in_amps, start_charging) tuples, in call order
        self.set_charging_calls = []

    def readData(self):
        """Return a state dict with the same keys the real controllers provide."""
        self.read_data_calls += 1
        return {
            "chargingpower": 0,
            "temperature": 0.0,
            "voltage_phases": [0, 0, 0],
            "is_connected": self._available,
            "is_charging": self._charging,
            "charging_current": self._level,
        }

    def setCharging(self, current: int, start_charging: bool) -> int:
        """Remember the request and apply it immediately (a real box needs seconds to react).

        Returns:
            200 as success code, -1 if the fake box is configured as unavailable.
        """
        self.set_charging_calls.append((current, start_charging))
        if not self._available:
            return -1
        self._level = current
        self._charging = start_charging
        return 200

    def isAvailable(self) -> bool:
        return self._available

    def isCharging(self) -> bool:
        return self._charging

    def getChargingLevel(self) -> int:
        return self._level

    def getRetryCount(self) -> int:
        return self._retry_count

    def setRetryCount(self, retrycount: int):
        self._retry_count = retrycount

    def isActiveChargingSession(self) -> bool:
        return self._active_session

    def setActiveChargingSession(self, status: bool):
        self._active_session = status

    def is_locked(self) -> int:
        return self._locked

    def set_locked(self, locked=True) -> bool:
        """Remember the lock state (the real controllers receive True/False from wallboxmanager)."""
        self._locked = 1 if locked else 0
        return True

    def getID(self) -> int:
        return self._id
