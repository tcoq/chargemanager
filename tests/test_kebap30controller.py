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
    register_values = {1000: [0, 3], 1020: [0, 3_500_000]}  # state 3 = charging, 3.5 kW as 32-bit mW value

    def __init__(self, host, port=502, timeout=3):
        pass

    def connect(self):
        return True

    def close(self):
        pass

    def read_holding_registers(self, address, *, count=1, device_id=1, no_response_expected=False):
        type(self).calls.append((address, count, device_id))
        if address not in self.register_values:
            raise ConnectionError("no response")  # like the real box on odd addresses
        return FakeResponse(self.register_values[address])


@pytest.fixture
def keba(db, monkeypatch):
    """A Kebap30Controller wired to the fake Modbus client, without the real 0.8 s register pauses."""
    FakeModbusClient.calls = []
    FakeModbusClient.register_values = {1000: [0, 3], 1020: [0, 3_500_000]}
    monkeypatch.setattr(kebap30controller, "ModbusTcpClient", FakeModbusClient)
    monkeypatch.setattr(kebap30controller.time, "sleep", lambda seconds: None)
    return kebap30controller.Kebap30Controller()


def test_readData_uses_device_id_keyword_for_registers(keba):
    """Both registers (1000 state, 1020 power) are read with device_id=255 (pymodbus 3.15 API)."""
    keba.readData()
    assert FakeModbusClient.calls == [(1000, 2, 255), (1020, 2, 255)]


def test_readData_reports_real_power_from_modbus(keba):
    """The 32-bit power register (mW) is converted to W and no estimation fallback is needed."""
    data = keba.readData()
    assert data["chargingpower"] == 3500
    assert data["ischarging"] == 1
    assert data["isconnected"] == 1


class FakeSocket:
    """UDP socket double that records sent datagrams; recvfrom times out like the real box."""

    sent = []

    def __init__(self, *args, **kwargs):
        """Accept and ignore the real socket constructor arguments."""

    def settimeout(self, seconds):
        """Ignore the timeout; recvfrom times out immediately anyway."""

    def sendto(self, data, address):
        """Record the datagram instead of sending it."""
        type(self).sent.append(data)

    def recvfrom(self, size):
        """Simulate the box not answering on our ephemeral port."""
        raise kebap30controller.socket.timeout()

    def close(self):
        """Nothing to close."""


@pytest.fixture
def udp(monkeypatch):
    """Replace the UDP socket so no network traffic happens."""
    FakeSocket.sent = []
    monkeypatch.setattr(kebap30controller.socket, "socket", FakeSocket)
    return FakeSocket


def _idle(keba, status=1, plug=7):
    """Configure the fake box: given state register value, plug register value (default: vehicle plugged) and 0 mW power."""
    FakeModbusClient.register_values = {1000: [0, status], 1004: [0, plug], 1020: [0, 0]}


def _online(keba):
    """Poll once so the controller is marked available (setCharging refuses otherwise)."""
    _idle(keba, 1)
    keba.readData()
    keba.low_power_count = 0


def test_new_controller_is_not_charging(keba):
    """A fresh controller must not claim to charge before any status was read."""
    assert keba.isCharging() is False


def test_readData_state_register_values(keba):
    """Register 1000 [0,1] is read as state 1 and [0,3] as state 3; address 1001 is never read."""
    _idle(keba, 1)
    keba.readData()
    keba.readData()
    assert keba.isCharging() is False
    FakeModbusClient.register_values = {1000: [0, 3], 1020: [0, 0]}
    keba.readData()
    keba.readData()
    assert keba.isCharging() is True
    assert all(call[0] != 1001 for call in FakeModbusClient.calls)


def test_state_1_requested_charge_is_not_charging_and_stop_sends_ena0(keba, udp):
    """State 1 with 0 W after a start request: not charging, 0 W shown, session reset, stop sends ena 0."""
    _online(keba)
    keba.setCharging(6, True)
    assert keba._session_active is True
    _idle(keba, 1)
    keba.readData()
    data = keba.readData()
    assert keba.isCharging() is False
    assert data["chargingpower"] == 0
    assert keba._session_active is False
    udp.sent = []
    _online(keba)
    keba.setCharging(0, False)
    assert b"ena 0" in udp.sent


def test_state_3_at_zero_power_is_charging(keba):
    """State 3 means charging even when the power register reads 0 W."""
    _idle(keba, 3)
    keba.readData()
    keba.readData()
    assert keba.isCharging() is True


def test_power_above_500w_is_charging(keba):
    """Measured power above 500 W counts as charging regardless of the state (except 1, no vehicle)."""
    _idle(keba, 2)
    FakeModbusClient.register_values[1020] = [0, 3_500_000]
    keba.readData()
    assert keba.isCharging() is True


def test_state_1_with_measured_power_is_not_charging(keba):
    """State 1 (no vehicle) overrides a measured 3.5 kW: power is forced to 0 W and not charging."""
    _idle(keba, 1)
    FakeModbusClient.register_values[1020] = [0, 3_500_000]
    data = keba.readData()
    assert data["chargingpower"] == 0
    keba.readData()
    assert keba.isCharging() is False


def test_state_2_requested_times_out(keba, udp):
    """State 2 without power after a request stops being 'charging' after more than 6 polls."""
    _online(keba)
    keba.setCharging(6, True)
    _idle(keba, 2)
    for _ in range(3):
        keba.readData()
    assert keba.isCharging() is True
    for _ in range(6):
        keba.readData()
    assert keba.isCharging() is False


def test_debounce_keeps_charging_after_real_charge(keba):
    """A single low-power poll after real charging keeps the previous 'charging' value."""
    keba.readData()
    assert keba.isCharging() is True
    _idle(keba, 3)
    keba.low_power_count = 0
    FakeModbusClient.register_values[1000] = [0, 0]
    keba.last_valid_power = 0
    keba.readData()
    assert keba.isCharging() is True


def test_status_read_failure_is_not_charging_and_warns_once(keba, caplog):
    """A failing status read gives 'not charging', one warning per failure episode, and no crash."""
    FakeModbusClient.register_values = {1020: [0, 0]}
    with caplog.at_level("WARNING"):
        keba.readData()
        keba.readData()
        keba.readData()
    assert keba.isCharging() is False
    assert len([r for r in caplog.records if r.levelname == "WARNING" and "Status register" in r.getMessage()]) == 1


def test_estimate_does_not_cause_charging(keba, udp):
    """The display estimate is not used for isCharging(): state 1 with a request stays not charging, 0 W."""
    _online(keba)
    keba.setCharging(6, True)
    _idle(keba, 1)
    data = keba.readData()
    assert data["chargingpower"] == 0
    assert keba.isCharging() is False


def test_setCharging_clamps_current_to_6_32(keba, udp):
    """Requested currents are clamped to 6..32 A before being sent."""
    _online(keba)
    keba.setCharging(1, True)
    _online(keba)
    keba.setCharging(100, True)
    assert b"curr 6000" in udp.sent
    assert b"curr 32000" in udp.sent


def test_setCharging_udp_timeout_returns_errorcode_0(keba, udp):
    """A missing UDP answer is not an error; the command was sent."""
    _online(keba)
    assert keba.setCharging(10, True) == {"errorcode": 0}


def test_reconnect_after_charge_with_state_1_is_not_charging(keba):
    """After a 3.5 kW charge and an offline phase, state 1 with 0 W must not look like charging."""
    keba.readData()
    assert keba.isCharging() is True
    keba._handle_offline()
    assert keba.isCharging() is False
    assert keba.last_valid_power == 0
    _idle(keba, 1)
    keba.readData()
    keba.readData()
    assert keba.isCharging() is False


def test_power_read_failure_clears_stale_power(keba):
    """A failing power register must not keep the old 3.5 kW value."""
    keba.readData()
    assert keba.last_valid_power > 0
    FakeModbusClient.register_values = {1000: [0, 1]}
    data = keba.readData()
    assert keba.last_valid_power == 0
    assert data["chargingpower"] == 0


def test_state_1_zeroes_power_immediately_after_charge(keba):
    """Right after charge end, state 1 gives 0 W and not charging without smoothing decay."""
    keba.readData()
    _idle(keba, 1)
    data = keba.readData()
    assert data["chargingpower"] == 0
    assert keba.last_valid_power == 0
    keba.readData()
    assert keba.isCharging() is False


def _poll_twice(keba):
    """Poll twice so the 2-poll debounce and state resets have taken effect."""
    keba.readData()
    return keba.readData()


def test_state_1_no_vehicle_plug_3_is_unavailable_and_resets(keba, udp):
    """State 1 + plug 3 (no vehicle): unavailable, isconnected 0, session and request reset."""
    _online(keba)
    keba.setCharging(6, True)
    _idle(keba, 1, 3)
    data = _poll_twice(keba)
    assert keba.isAvailable() is False
    assert data["isconnected"] == 0
    assert keba._session_active is False
    assert keba._charging_requested is False
    assert keba.setCharging(6, True) == {"errorcode": 1}


def test_state_1_vehicle_plugged_stays_available(keba):
    """State 1 + plug 5 or 7 (car plugged, e.g. after ena 0) stays available to allow a later ena 1."""
    for plug in (5, 7):
        _idle(keba, 1, plug)
        keba.readData()
        assert keba.isAvailable() is True


def test_state_5_follows_plug_register(keba):
    """State 5 (suspended) + plug 3 is unavailable, + plug 7 is available."""
    _idle(keba, 5, 3)
    keba.readData()
    assert keba.isAvailable() is False
    _idle(keba, 5, 7)
    keba.readData()
    assert keba.isAvailable() is True


def test_state_2_and_3_do_not_read_plug_register(keba):
    """State 2/3 imply a vehicle: register 1004 is not read and the box stays available."""
    for state in (2, 3):
        FakeModbusClient.calls = []
        _idle(keba, state, 0)
        keba.readData()
        assert all(call[0] != 1004 for call in FakeModbusClient.calls)
        assert keba.isAvailable() is True


def test_power_above_500w_keeps_available_despite_plug(keba):
    """Measured power above 500 W means a vehicle, independent of the plug value."""
    _idle(keba, 5, 0)
    FakeModbusClient.register_values[1020] = [0, 3_500_000]
    keba.readData()
    assert keba.isAvailable() is True


def test_plug_read_failure_stays_available_and_warns_once(keba, caplog):
    """An unreadable plug register means unknown: box stays available, one warning only."""
    _idle(keba, 1)
    del FakeModbusClient.register_values[1004]
    with caplog.at_level("WARNING"):
        keba.readData()
        keba.readData()
    assert keba.isAvailable() is True
    assert len([r for r in caplog.records if r.levelname == "WARNING" and "Plug register" in r.getMessage()]) == 1


def test_status_read_failure_with_no_vehicle_plug_is_unavailable(keba):
    """An unreadable status does not count as 2/3; plug 3 then decides: unavailable."""
    FakeModbusClient.register_values = {1004: [0, 3], 1020: [0, 0]}
    keba.readData()
    assert keba.isAvailable() is False


def test_connect_failure_is_unavailable(keba, monkeypatch):
    """Modbus not reachable: offline as before."""
    monkeypatch.setattr(FakeModbusClient, "connect", lambda self: False)
    keba.readData()
    assert keba.isAvailable() is False


def test_start_after_no_vehicle_sends_ena_1_again(keba, udp):
    """After a no-vehicle reset and a re-plug, a start sends ena 1 and curr 6000 again."""
    _online(keba)
    keba.setCharging(6, True)
    _idle(keba, 1, 3)
    _poll_twice(keba)
    _idle(keba, 1, 7)
    keba.readData()
    udp.sent = []
    keba.setCharging(6, True)
    assert udp.sent[:2] == [b"ena 1", b"curr 6000"]
