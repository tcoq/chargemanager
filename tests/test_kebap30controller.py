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


def test_readData_reports_real_power_from_modbus(keba):
    """The 32-bit power register (mW) is converted to W; both registers are read with device_id=255 (pymodbus 3.15 API)."""
    data = keba.readData()
    assert data["chargingpower"] == 3500
    assert data["ischarging"] == 1
    assert data["isconnected"] == 1
    # Why: the old `slave=` keyword fails on pymodbus 3.15, so the exact register/count/device_id triples are pinned.
    assert FakeModbusClient.calls == [(1000, 2, 255), (1020, 2, 255)]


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


@pytest.mark.parametrize("state, plug, power_mw, expected_charging, expected_available, expected_power", [
    (1, 3, 0, False, False, 0),             # no vehicle: plug register decides, unavailable
    (5, 3, 0, False, False, 0),             # suspended, plug says no vehicle
    (5, 7, 0, False, True, 0),              # suspended, vehicle plugged
    (3, 7, 0, True, True, 0),               # state 3 means charging even at 0 W
    (2, 7, 3_500_000, True, True, 3500),    # measured power above 500 W counts as charging
    (1, 7, 3_500_000, False, True, 0),      # US-12 phantom charging: state 1 forces 0 W and not charging
], ids=["state1_plug3", "state5_plug3", "state5_plug7", "state3_zero_power", "state2_3500w", "state1_phantom_3500w"])
def test_state_table_charging_and_availability(keba, state, plug, power_mw, expected_charging, expected_available,
                                               expected_power):
    """(state, plug, power) -> (isCharging, isAvailable, chargingpower) for pure status polls without a start request."""
    _idle(keba, state, plug)
    FakeModbusClient.register_values[1020] = [0, power_mw]
    keba.readData()  # two polls so the 2-poll debounce has taken effect
    data = keba.readData()
    assert keba.isCharging() is expected_charging
    assert keba.isAvailable() is expected_available
    assert data["chargingpower"] == expected_power
    # Why: register 1001 returns errors on the real box and must never be polled.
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
        data = keba.readData()
    assert keba.isCharging() is False
    assert data["chargingpower"] == 0
    assert len([r for r in caplog.records if r.levelname == "WARNING" and "Status register" in r.getMessage()]) == 1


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


def test_power_read_failure_clears_stale_power(keba):
    """A failing power register must not keep the old 3.5 kW value."""
    keba.readData()
    assert keba.last_valid_power > 0
    FakeModbusClient.register_values = {1000: [0, 1]}
    data = keba.readData()
    assert keba.last_valid_power == 0
    assert data["chargingpower"] == 0


def test_state_1_after_charge_shows_no_charging_and_zero_power(keba):
    """After a real 3.5 kW charge, state 1 gives 0 W / not charging at once and also after a reconnect (offline phase)."""
    keba.readData()
    assert keba.isCharging() is True
    _idle(keba, 1)
    data = keba.readData()
    assert data["chargingpower"] == 0
    assert keba.last_valid_power == 0
    keba.readData()
    assert keba.isCharging() is False
    # Reconnect scenario: charge again, drop offline, come back with state 1 and 0 W (no stale 'charging').
    FakeModbusClient.register_values = {1000: [0, 3], 1020: [0, 3_500_000]}
    keba.readData()
    assert keba.isCharging() is True
    keba._handle_offline()
    assert keba.isCharging() is False
    assert keba.last_valid_power == 0
    _idle(keba, 1)
    keba.readData()
    data = keba.readData()
    assert keba.isCharging() is False
    assert data["chargingpower"] == 0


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


def test_state_2_and_3_do_not_read_plug_register(keba):
    """State 2/3 imply a vehicle: register 1004 is not read and the box stays available."""
    for state in (2, 3):
        FakeModbusClient.calls = []
        _idle(keba, state, 0)
        keba.readData()
        assert all(call[0] != 1004 for call in FakeModbusClient.calls)
        assert keba.isAvailable() is True


def test_plug_read_failure_stays_available_and_warns_once(keba, caplog):
    """An unreadable plug register means unknown: box stays available, one warning only."""
    _idle(keba, 1)
    del FakeModbusClient.register_values[1004]
    with caplog.at_level("WARNING"):
        keba.readData()
        data = keba.readData()
    assert keba.isAvailable() is True
    assert keba.isCharging() is False
    assert data["chargingpower"] == 0
    assert len([r for r in caplog.records if r.levelname == "WARNING" and "Plug register" in r.getMessage()]) == 1


@pytest.mark.parametrize("registers, connect_ok", [
    ({1004: [0, 3], 1020: [0, 0]}, True),   # status unreadable: plug 3 then decides
    ({1000: [0, 3], 1020: [0, 0]}, False),  # Modbus not reachable at all
], ids=["status_read_failure_plug3", "connect_failure"])
def test_read_failures_are_unavailable_and_not_charging(keba, monkeypatch, registers, connect_ok):
    """An unreadable status (plug 3) or an unreachable Modbus endpoint: unavailable, not charging, 0 W."""
    FakeModbusClient.register_values = registers
    if not connect_ok:
        monkeypatch.setattr(FakeModbusClient, "connect", lambda self: False)
    data = keba.readData()
    assert keba.isAvailable() is False
    assert keba.isCharging() is False
    assert data["chargingpower"] == 0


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
