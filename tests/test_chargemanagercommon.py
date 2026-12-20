"""Tests for the shared helpers: power ranges, charge currents, charge mode and wallbox state."""
import pytest

import chargemanagercommon as common


# --- getPowerRange ----------------------------------------------------------------------------------

@pytest.mark.parametrize("power, expected", [
    (0, 0), (500, 0),          # below the first step nothing is available
    (501, 500), (800, 500),
    (1500, 1100),
    (1501, 1400),              # first value where 1-phase charging (6 A) can start
    (2800, 2600), (2801, 2800),  # first value for 2-phase charging
    (4650, 4200), (4651, 4650),  # first value for 3-phase charging
    (10400, 9500), (10401, 10000), (50000, 10000),  # capped at 10000
])
def test_getPowerRange_maps_boundaries(power, expected):
    """Power values are rounded *down* into fixed steps; the upper boundary of a step belongs to the lower step."""
    assert common.getPowerRange(power) == expected


def test_getPowerRange_is_monotonic():
    """A higher available power must never map to a lower range (would make charging flap)."""
    ranges = [common.getPowerRange(p) for p in range(0, 12000, 10)]
    assert ranges == sorted(ranges)


# --- getCurrent -------------------------------------------------------------------------------------

@pytest.mark.parametrize("phases, power_range, expected_amps", [
    (1, 1400, 6), (1, 2800, 12), (1, 3500, 15), (1, 10000, 15),
    (2, 2800, 6), (2, 4650, 10), (2, 6950, 15),
    (3, 4650, 6), (3, 6950, 10), (3, 10000, 15),
])
def test_getCurrent_per_phase_count(db, phases, power_range, expected_amps):
    """The charge current (A) depends on the number of phases the wallbox can use."""
    db.set_wallbox(1, connected=1, phases=phases)
    assert common.getCurrent(power_range, 1) == expected_amps


@pytest.mark.parametrize("phases", [1, 2, 3])
def test_getCurrent_stays_within_safe_limits(db, phases):
    """Safety net: whatever range is requested the current stays within 6..15 A (minimum and project maximum)."""
    db.set_wallbox(1, connected=1, phases=phases)
    for power_range in range(0, 15000, 50):
        assert 6 <= common.getCurrent(power_range, 1) <= 15


def test_getCurrent_unknown_wallbox_falls_back_to_minimum(db):
    """If the phase count is unknown (id not found) the lowest, safe current is used."""
    assert common.getCurrent(10000, 99) == 6


# --- charge mode ------------------------------------------------------------------------------------

def test_default_chargemode_is_disabled(db):
    """After a fresh database setup nothing may charge until the user chooses a mode."""
    assert common.getChargemode() == common.DISABLED_MODE


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
def test_setChargemode_persists_valid_modes(db, mode):
    """Valid modes are stored and read back unchanged."""
    common.setChargemode(mode)
    assert common.getChargemode() == mode


@pytest.mark.parametrize("invalid", [-1, 4, 99])
def test_setChargemode_ignores_invalid_modes(db, invalid):
    """Out-of-range modes must not overwrite the current mode."""
    common.setChargemode(common.SLOW_MODE)
    common.setChargemode(invalid)
    assert common.getChargemode() == common.SLOW_MODE


# --- wallbox state ----------------------------------------------------------------------------------

def test_isAnyWallboxConnected(db):
    """Reports 1 as soon as at least one wallbox row is marked connected, otherwise 0."""
    assert common.isAnyWallboxConnected() == 0
    db.set_wallbox(2, connected=1)
    assert common.isAnyWallboxConnected() == 1


def test_getPhases_returns_stored_value_or_minus_one(db):
    """Known wallbox ids return their phase count, unknown ids return -1."""
    db.set_wallbox(1, phases=3)
    assert common.getPhases(1) == 3
    assert common.getPhases(42) == -1


def test_getActiveWallboxId_returns_connected_box(db):
    """The id of the first connected wallbox is returned (regression: the query used a non-existing column)."""
    db.set_wallbox(2, connected=1)
    assert common.getActiveWallboxId() == 2


def test_getActiveWallboxId_without_connected_box_returns_minus_one(db):
    """-1 signals that no vehicle is connected to any wallbox."""
    assert common.getActiveWallboxId() == -1


# --- StdevFunc --------------------------------------------------------------------------------------

def test_StdevFunc_matches_sample_standard_deviation():
    """The SQLite aggregate used for cloud detection must equal the sample standard deviation."""
    import statistics

    values = [1000, 3000, 2000, 5000, 4000]
    func = common.StdevFunc()
    for value in values:
        func.step(value)
    assert func.finalize() == pytest.approx(statistics.stdev(values))


def test_StdevFunc_needs_at_least_two_values():
    """With fewer than two values there is no deviation (None), so no cloud decision is made."""
    func = common.StdevFunc()
    func.step(1000)
    assert func.finalize() is None
