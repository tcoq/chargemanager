"""Tests for the KEBA P30 controller's Modbus telemetry (no real device, no network)."""
import pytest

from wallbox import kebap30controller


class FakeResponse:
    """Minimal stand-in for a pymodbus register response."""

    def __init__(self, registers):
        self.registers = registers

    def isError(self):
        return False


class FakeModbusClient:
    """Modbus client double with the *same keyword-only signature as pymodbus 3.15*.

    Passing the old `slave=` keyword therefore raises a TypeError exactly like the real library,
    which is the failure this test guards against.
    """

    calls = []
    register_values = {1001: [3], 1020: [0, 3_500_000]}  # state 3 = charging, 3.5 kW as 32-bit mW value

    def __init__(self, host, port=502, timeout=3):
        pass

    def connect(self):
        return True

    def close(self):
        pass

    def read_holding_registers(self, address, *, count=1, device_id=1, no_response_expected=False):
        type(self).calls.append((address, count, device_id))
        return FakeResponse(self.register_values[address])


@pytest.fixture
def keba(db, monkeypatch):
    """A Kebap30Controller wired to the fake Modbus client, without the real 0.8 s register pauses."""
    FakeModbusClient.calls = []
    monkeypatch.setattr(kebap30controller, "ModbusTcpClient", FakeModbusClient)
    monkeypatch.setattr(kebap30controller.time, "sleep", lambda seconds: None)
    return kebap30controller.Kebap30Controller()


def test_readData_uses_device_id_keyword_for_registers(keba):
    """Both registers (1001 state, 1020 power) are read with device_id=255 (pymodbus 3.15 API)."""
    keba.readData()
    assert FakeModbusClient.calls == [(1001, 1, 255), (1020, 2, 255)]


def test_readData_reports_real_power_from_modbus(keba):
    """The 32-bit power register (mW) is converted to W and no estimation fallback is needed."""
    data = keba.readData()
    assert data["chargingpower"] == 3500
    assert data["ischarging"] == 1
    assert data["isconnected"] == 1
