"""Tests for the charge strategy in chargemanager.py (slow / fast / tracked, cloud and battery protection).

All scenarios run against a temporary SQLite database; no real device is contacted.
Time-dependent SQL uses the database clock, so measurements are inserted relative to 'now'.
"""
import pytest

import chargemanagercommon as common


def _prepare(db, mode, available, soc=80, battery_power=0, phases=1):
    """Set up a connected 1-phase wallbox, a charge mode and 8 minutes of constant PV data."""
    db.set_wallbox(1, connected=1, phases=phases)
    db.set_chargemode(mode)
    db.fill_modbus(available=available, soc=soc, battery_power=battery_power)


# --- _applyCloudyThrottle ---------------------------------------------------------------------------

def test_cloudy_throttle_reduces_power_in_steps(cm):
    """Under clouds only part of the available range is used; the more headroom, the less aggressive the cut."""
    assert cm._applyCloudyThrottle(5000, 1400) == (3300, False)  # large surplus: keep 2000 W above minimum
    assert cm._applyCloudyThrottle(3500, 1400) == (2350, True)
    assert cm._applyCloudyThrottle(2700, 1400) == (1900, True)
    assert cm._applyCloudyThrottle(2000, 1400) == (1400, True)   # little headroom: only the minimum charge


# --- _readPowerData ---------------------------------------------------------------------------------

def test_readPowerData_returns_new_and_previous_window(db, cm):
    """Rows 0-4 min old form the 'new' range, rows 4-8 min old the 'previous' range; SOC/battery from the new window."""
    db.insert_modbus(60, available=3000, soc=70, battery_power=-100)
    db.insert_modbus(120, available=3000, soc=72, battery_power=-300)
    db.insert_modbus(360, available=1200, soc=65, battery_power=0)
    new_range, prev_range, soc, battery = cm._readPowerData()
    assert new_range == common.getPowerRange(3000)
    assert prev_range == common.getPowerRange(1200)
    assert soc == 72
    assert battery == -300


def test_readPowerData_without_data_returns_zeros(db, cm):
    """No measurements (e.g. inverter in standby) means no available power."""
    assert cm._readPowerData() == (0, 0, 0, 0)


# --- calcEfficientChargingStrategy: modes -----------------------------------------------------------

def test_tracked_mode_charges_with_enough_pv(db, cm, set_hour):
    """TRACKED: with 5000 W surplus charging is allowed and the power range is published."""
    set_hour(12)
    _prepare(db, common.TRACKED_MODE, available=5000)
    cm.calcEfficientChargingStrategy()
    controls = db.controls()
    assert controls["chargingPossible"] == 1
    assert controls["availablePowerRange"] == common.getPowerRange(5000)


def test_tracked_mode_does_not_charge_below_minimum(db, cm, set_hour):
    """TRACKED: surplus below the 1-phase minimum (1400 W) must not allow charging (no grid power).

    Evening hour on purpose: during the day the controller would fall back to SLOW instead
    (see test_tracked_falls_back_to_slow_when_pv_vanishes_at_daytime).
    """
    set_hour(20)
    _prepare(db, common.TRACKED_MODE, available=1300)
    cm.calcEfficientChargingStrategy()
    assert db.controls()["chargingPossible"] == 0


def test_slow_mode_charges_without_pv(db, cm, set_hour):
    """SLOW ignores solar production: charging stays allowed even with zero surplus."""
    set_hour(12)
    _prepare(db, common.SLOW_MODE, available=0, soc=10)
    cm.CHARGEMODE_AUTO = 0
    cm.calcEfficientChargingStrategy()
    assert db.controls()["chargingPossible"] == 1


def test_fast_mode_charges_without_pv(db, cm, set_hour):
    """FAST ignores solar production: charging stays allowed even with zero surplus."""
    set_hour(12)
    _prepare(db, common.FAST_MODE, available=0)
    cm.calcEfficientChargingStrategy()
    assert db.controls()["chargingPossible"] == 1


@pytest.mark.parametrize("phases, available, expected_possible", [
    (1, 1700, 1),   # range 1700 >= 1400 W (1-phase minimum)
    (2, 2000, 0),   # range 1900 < 2800 W (2-phase minimum)
    (2, 3000, 1),   # range 2800 >= 2800 W
    (3, 4000, 0),   # range 3800 < 4500 W (3-phase minimum)
    (3, 5000, 1),   # range 4650 >= 4500 W
])
def test_minimum_charge_depends_on_phases_of_connected_wallbox(db, cm, set_hour, phases, available, expected_possible):
    """The minimum surplus to start charging follows the phase count of the connected wallbox (1400/2800/4500 W).

    Regression for getActiveWallboxId(): it used to return -1 always, so the 1-phase minimum was applied
    to every wallbox. Evening hour so TRACKED does not fall back to SLOW.
    """
    set_hour(20)
    _prepare(db, common.TRACKED_MODE, available=available, phases=phases)
    cm.calcEfficientChargingStrategy()
    assert db.controls()["chargingPossible"] == expected_possible


# --- calcEfficientChargingStrategy: automatic SLOW -> TRACKED ---------------------------------------

def test_auto_switch_slow_to_tracked(db, cm, set_hour):
    """SLOW switches to TRACKED once surplus (>= min + 400 W) and battery SOC (> start SOC) are sufficient."""
    set_hour(12)
    _prepare(db, common.SLOW_MODE, available=3000, soc=80)
    cm.calcEfficientChargingStrategy()
    assert common.getChargemode() == common.TRACKED_MODE
    assert cm.canSwitchToTracked is False  # only once per charging session


def test_no_auto_switch_when_battery_too_low(db, cm, set_hour):
    """The house battery must be charged enough (SOC > 60 % by default) before tracked charging starts."""
    set_hour(12)
    _prepare(db, common.SLOW_MODE, available=3000, soc=50)
    cm.calcEfficientChargingStrategy()
    assert common.getChargemode() == common.SLOW_MODE


def test_no_auto_switch_when_disabled_in_settings(db, cm, set_hour):
    """chargemode.auto = 0 keeps the mode that the user selected."""
    set_hour(12)
    _prepare(db, common.SLOW_MODE, available=3000, soc=80)
    cm.CHARGEMODE_AUTO = 0
    cm.calcEfficientChargingStrategy()
    assert common.getChargemode() == common.SLOW_MODE


def test_no_auto_switch_after_flag_was_used(db, cm, set_hour):
    """canSwitchToTracked guards against flapping: after one switch per session no further automatic switch."""
    set_hour(12)
    _prepare(db, common.SLOW_MODE, available=3000, soc=80)
    cm.canSwitchToTracked = False
    cm.calcEfficientChargingStrategy()
    assert common.getChargemode() == common.SLOW_MODE


# --- calcEfficientChargingStrategy: TRACKED -> SLOW when the sun is gone ----------------------------

def test_tracked_falls_back_to_slow_when_pv_vanishes_at_daytime(db, cm, set_hour):
    """During the day TRACKED without surplus falls back to SLOW and re-enables the one-time switch."""
    set_hour(12)
    _prepare(db, common.TRACKED_MODE, available=0)
    cm.canSwitchToTracked = False
    cm.calcEfficientChargingStrategy()
    assert common.getChargemode() == common.SLOW_MODE
    assert cm.canSwitchToTracked is True


def test_tracked_stays_tracked_at_night(db, cm, set_hour):
    """Outside 08-16 h no fallback to SLOW happens (no battery-supported charging at night)."""
    set_hour(20)
    _prepare(db, common.TRACKED_MODE, available=0)
    cm.calcEfficientChargingStrategy()
    assert common.getChargemode() == common.TRACKED_MODE
    assert db.controls()["chargingPossible"] == 0


# --- calcEfficientChargingStrategy: power stabilisation ---------------------------------------------

def test_new_power_level_needs_stable_period(db, cm, set_hour):
    """After a result is applied, a changed power level only takes effect after POWER_STABLE_SEC (30 cycles)."""
    set_hour(12)
    _prepare(db, common.TRACKED_MODE, available=5000)
    cm.calcEfficientChargingStrategy()
    assert db.controls()["availablePowerRange"] == common.getPowerRange(5000)

    # PV drops: replace measurements with 2000 W surplus
    db._execute("DELETE FROM modbus")
    db.fill_modbus(available=2000, soc=80)
    for _ in range(30):  # 30 cycles = 300 s: the old value must be kept
        cm.calcEfficientChargingStrategy()
        assert db.controls()["availablePowerRange"] == common.getPowerRange(5000)
    cm.calcEfficientChargingStrategy()  # 31st cycle applies the new level
    assert db.controls()["availablePowerRange"] == common.getPowerRange(2000)


# --- _updateBatteryProtection -----------------------------------------------------------------------

def test_battery_protection_activates_after_sustained_consumption(cm):
    """Battery drawn above the allowed limit for ~2 minutes (13 cycles) activates the protection."""
    for _ in range(12):
        cm._updateBatteryProtection(-3000, True, 1400)
    assert cm.batteryProtActive is False
    cm._updateBatteryProtection(-3000, True, 1400)
    assert cm.batteryProtActive is True


def test_battery_protection_ignores_normal_consumption(cm):
    """Consumption below BATTERY_MAX_CONSUMPTION (2600 W) never activates the protection."""
    for _ in range(100):
        cm._updateBatteryProtection(-2000, True, 1400)
    assert cm.batteryProtActive is False


def test_battery_protection_deactivates_slowly(cm):
    """Deactivation needs ~10 minutes of normal battery behaviour (counter decreases by 1 per cycle)."""
    for _ in range(13):
        cm._updateBatteryProtection(-3000, True, 1400)
    for _ in range(59):
        cm._updateBatteryProtection(0, True, 1400)
    assert cm.batteryProtActive is True
    cm._updateBatteryProtection(0, True, 1400)
    assert cm.batteryProtActive is False


def test_battery_protection_switches_tracked_to_slow(db, cm):
    """Once active, the protection switches TRACKED to SLOW as soon as no PV surplus is left.

    The counter only rises while charging is possible (the battery is being drained *because* of charging),
    so activation uses chargingPossible=True and the mode switch happens in a later cycle without surplus.
    """
    db.set_chargemode(common.TRACKED_MODE)
    for _ in range(13):
        cm._updateBatteryProtection(-3000, True, 1400)
    assert common.getChargemode() == common.TRACKED_MODE  # still enough surplus: no switch yet
    cm._updateBatteryProtection(-3000, False, 1400)
    assert common.getChargemode() == common.SLOW_MODE


def test_battery_protection_keeps_fast_mode(db, cm):
    """A user-selected FAST mode is never changed by the battery protection."""
    db.set_chargemode(common.FAST_MODE)
    for _ in range(13):
        cm._updateBatteryProtection(-3000, True, 1400)
    cm._updateBatteryProtection(-3000, False, 1400)
    assert common.getChargemode() == common.FAST_MODE


# --- _isCloudyCondition -----------------------------------------------------------------------------

def _insert_pv_series(db, values):
    """Insert PV production values spread over the last 14 minutes (oldest first)."""
    step = 14 * 60 // len(values)
    for index, value in enumerate(values):
        db.insert_modbus(14 * 60 - index * step, pvprod=value)


def test_stable_production_is_not_cloudy(db, cm):
    """A steady PV curve (even with a falling trend) never triggers cloud mode."""
    _insert_pv_series(db, [5000 - 20 * i for i in range(28)])
    for _ in range(40):
        assert cm._isCloudyCondition() is False


def test_volatile_production_becomes_cloudy_and_recovers(db, cm):
    """Strong swings raise the cloud counter (+2 per cycle) until cloud mode is active; calm data lowers it again."""
    _insert_pv_series(db, [6000, 1000] * 14)
    results = [cm._isCloudyCondition() for _ in range(20)]
    assert results[0] is False
    assert results[-1] is True

    db._execute("DELETE FROM modbus")
    _insert_pv_series(db, [4000] * 28)
    for _ in range(45):  # counter was 70, decreases by 1 per cycle until it drops to 30
        cloudy = cm._isCloudyCondition()
    assert cloudy is False


def test_cloud_detection_without_data_keeps_state(db, cm):
    """Without measurements (<= 1 row) the previous cloud state is returned unchanged."""
    cm.cloudyModeActive = True
    assert cm._isCloudyCondition() is True


# --- cleanupData ------------------------------------------------------------------------------------

def test_cleanupData_deletes_only_old_chargelog_rows(db, cm):
    """Chargelog rows older than 72 h are removed, recent ones stay."""
    db._execute("INSERT INTO chargelog VALUES (datetime('now','-80 hour','localtime'), 0, 0)")
    db._execute("INSERT INTO chargelog VALUES (datetime('now','-1 hour','localtime'), 0, 0)")
    cm.cleanupData()
    assert db.count("chargelog") == 1
