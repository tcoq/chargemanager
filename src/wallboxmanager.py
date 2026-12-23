#!/usr/bin/python3
#
# --------------------------------------------------------------------------- #
# Wallbox Manager: Reads data from multiple wallboxes (NRGKick, Pulsar, KEBA)
# and manages charging strategies based on available solar power.
# --------------------------------------------------------------------------- #

import pytz, os
from datetime import datetime
import time
import traceback
import chargemanagercommon
import logging
from wallbox import nrgkickcontroller
from wallbox import pulsarwallboxcontroller
from wallbox import kebap30controller

# Setup logging and timezone
log = logging.getLogger(__name__)
os.environ['TZ'] = 'Europe/Berlin'
tz = pytz.timezone('Europe/Berlin')
time.tzset()

READ_WRITE_INTERVAL_SEC = 4

def saveWallboxData(deviceDict, deviceID):
    """Updates the 'wallboxes' table with current live telemetry."""
    con = chargemanagercommon.getDBConnection()
    timestamp = datetime.now(tz)
    try:
        cur = con.cursor()
        update_sql = """
        UPDATE wallboxes SET 
            timestamp = ?, 
            chargingpower = ?, 
            temperature = ?, 
            phases = ?, 
            errorcode = ?, 
            connected = ?, 
            ischarging = ?, 
            chargingcurrent = ?
        WHERE id = ?
        """
        values = (
            str(timestamp),
            int(deviceDict['chargingpower']),
            int(deviceDict['temperature']),
            int(deviceDict['phases']),
            int(deviceDict['errorcode']),  
            int(deviceDict['isconnected']),
            int(deviceDict['ischarging']),
            int(deviceDict['chargingcurrent']),
            deviceID
        )
        cur.execute(update_sql, values)
        con.commit()
        cur.close()
    except:
        log.error(f"Error updating wallboxes table: {traceback.format_exc()}") 
    finally:
        con.close()

def refreshControlEnabled(current):
    """Return the control switch state, re-read from the settings only if they changed.

    Args:
        current: last known state (1 = control on, 0 = wallboxes ignored).

    Returns:
        The new state (0 or 1). Resets WALLBOXMANAGER_SETTINGS_DIRTY when the settings were re-read.
        Safety relevance: a settings change takes effect without restarting the service.
    """
    if chargemanagercommon.WALLBOXMANAGER_SETTINGS_DIRTY:
        # getSettings() returns an empty dict on a database error and isControlEnabled() would then
        # report 1. Keep the dirty flag in that case, otherwise a switch set to 0 would be lost.
        if chargemanagercommon.CONTROLENABLED in chargemanagercommon.getSettings():
            current = chargemanagercommon.isControlEnabled()
            chargemanagercommon.WALLBOXMANAGER_SETTINGS_DIRTY = False
    return current

def releaseWallboxes(devices):
    """Hand over the wallboxes when the control is switched off (1 -> 0), once.

    Resets only software state: retry counter, mutual-exclusion lock and active-session flag of each
    device, and sets connected/ischarging/chargingpower of the 'wallboxes' table to 0 so that stale
    rows do not mislead the UI, the smart plug or the strategy. It sends NO command to any device and
    does NOT stop a running charge session (owner decision); the box continues on its own settings.

    Args:
        devices: list of wallbox controllers (NRGKick, Pulsar, KEBA P30).
    """
    for device in devices:
        device.setRetryCount(0)
        device.set_locked(False)
        device.setActiveChargingSession(False)
    con = chargemanagercommon.getDBConnection()
    try:
        cur = con.cursor()
        cur.execute("UPDATE wallboxes SET connected = 0, ischarging = 0, chargingpower = 0")
        con.commit()
        cur.close()
    except Exception:
        log.error(f"Error resetting wallboxes table: {traceback.format_exc()}")
    finally:
        con.close()

def main():
    """Main loop of the wallbox manager: polls the wallboxes and applies the charging strategy.

    Runs endless, one cycle every READ_WRITE_INTERVAL_SEC seconds. No parameters, no return value.
    Side effects: reads/writes the 'wallboxes' table, sends commands to the wallboxes.
    Safety relevance: when the control switch is off, no wallbox is polled and no command is sent;
    the switch is evaluated at the start of each cycle, before each device, right after readData()
    (before any auto-switch or offline handling), inside the retry wait and before the chargelog entry.
    A vehicle that starts charging on its own while the mode is DISABLED gets the default mode of
    getDefaultChargemode() (SLOW, or FAST = 15 A in the winter window with a low house battery). The
    default is evaluated only at that moment; a mode selected by the user always wins.
    """
    log.info(f"Module {__name__} started...")

    # Initialize controllers
    nrgkick = nrgkickcontroller.NrgkickController()
    pulsar = pulsarwallboxcontroller.PulsarWallboxController()
    kebap30 = kebap30controller.Kebap30Controller()

    devices = [nrgkick, pulsar, kebap30]

    controlEnabled = 1
    controlWasEnabled = True

    while True:
        try:
            controlEnabled = refreshControlEnabled(controlEnabled)
            if (controlEnabled == 0):
                # control switched off: no polling and no commands, the wallboxes are treated as not present
                if (controlWasEnabled):
                    log.info("Wallbox control disabled in settings. Wallboxes are ignored.")
                    releaseWallboxes(devices)
                    controlWasEnabled = False
                time.sleep(READ_WRITE_INTERVAL_SEC)
                continue
            controlWasEnabled = True

            chargemode = chargemanagercommon.getChargemode()
            chargingPossible_global = 0
            availablePowerRange = 0
            
            # This will hold the sum of all charging power for the current cycle
            total_cycle_charging_power = 0
            
            for device in devices:
                # the switch may be turned off in the middle of a cycle: no further device access,
                # no offline handling and no mode change for the remaining devices
                controlEnabled = refreshControlEnabled(controlEnabled)
                if (controlEnabled == 0):
                    break

                # 1. Read hardware telemetry
                deviceDict = device.readData()

                # the switch may be turned off while the (slow) poll is running: no auto-switch to SLOW,
                # no offline handling (DISABLED fallback) and no other command after that
                controlEnabled = refreshControlEnabled(controlEnabled)
                if (controlEnabled == 0):
                    break
                
                # 2. Persist live status for UI/Dashboard
                saveWallboxData(deviceDict, device.getID())

                # 3. COLLECT DATA FOR CONSOLIDATED LOG
                # Add up power, treating negative values as 0
                current_device_power = int(deviceDict.get('chargingpower', 0))
                if current_device_power > 0:
                    total_cycle_charging_power += current_device_power

                # 4. MUTUAL EXCLUSION (Only one wallbox may charge at a time)
                if (device.isCharging()):
                    for lockeddevices in devices:
                        if lockeddevices.getID() != device.getID():
                            lockeddevices.set_locked(True)
                        else:
                            lockeddevices.set_locked(False)
                elif not any(d.isCharging() for d in devices):
                    # nobody is charging any more -> unlock 
                    device.set_locked(False)

                # 5. CONTROL LOGIC (Only proceed if device is available and not locked)
                if (device.isAvailable() and not device.is_locked()):
                    
                    if (chargemode == chargemanagercommon.DISABLED_MODE and device.isCharging() and not device.isActiveChargingSession()):
                        # the cycle's mode may be outdated after the slow polls: never overwrite a mode
                        # the user has selected in the meantime
                        selectedMode = chargemanagercommon.getChargemode()
                        if (selectedMode in (chargemanagercommon.FAST_MODE, chargemanagercommon.SLOW_MODE,
                                             chargemanagercommon.TRACKED_MODE)):
                            chargemode = selectedMode
                        else:
                            chargemode = chargemanagercommon.getDefaultChargemode(datetime.now(tz).date())
                            modeName = "FAST_MODE" if chargemode == chargemanagercommon.FAST_MODE else "SLOW_MODE"
                            log.info(f"ID {device.getID()}: Vehicle initiated charging. Auto-switching to {modeName}.")
                            chargemanagercommon.setChargemode(chargemode)
                        device.setActiveChargingSession(True)
                    
                    con = chargemanagercommon.getDBConnection()              
                    try:
                        cur = con.cursor()
                        cur.execute("SELECT availablePowerRange, chargingPossible FROM controls")
                        data = cur.fetchone()
                        cur.close()
                        availablePowerRange = data[0]
                        chargingPossible_local = data[1]
                        # Track if at least one box is allowed to charge
                        if chargingPossible_local == 1:
                            chargingPossible_global = 1
                    except:
                        log.error(f"DB Fetch error: {traceback.format_exc()}") 
                        con.close()
                        continue
                    finally:
                        con.close()

                    chargePowerValue = 6
                    if (chargemode == chargemanagercommon.DISABLED_MODE):
                        chargePowerValue = device.getChargingLevel()
                        chargingPossible_local = 0
                    elif (chargemode == chargemanagercommon.FAST_MODE):
                        chargePowerValue = 15
                        chargingPossible_local = 1
                    elif (chargemode == chargemanagercommon.SLOW_MODE):
                        chargePowerValue = 6
                        chargingPossible_local = 1
                    else:
                        chargePowerValue = chargemanagercommon.getCurrent(availablePowerRange, device.getID())
                    
                    if (device.getChargingLevel() != chargePowerValue or device.isCharging() != chargingPossible_local):
                        log.info(f"Control Trigger (ID {device.getID()}): mode={chargemode}, possible={chargingPossible_local}, target={chargePowerValue}A")
                        
                        successful = False
                        for retry in range(3):
                            # the switch may be turned off during the 13 s wait: stop talking to the device at once
                            controlEnabled = refreshControlEnabled(controlEnabled)
                            if (controlEnabled == 0):
                                break
                            device.setCharging(chargePowerValue, bool(chargingPossible_local))
                            log.info(f"Retry {retry} for ID {device.getID()}: Start={chargingPossible_local}, Current={chargePowerValue}A")
                            
                            time.sleep(13)

                            controlEnabled = refreshControlEnabled(controlEnabled)
                            if (controlEnabled == 0):
                                break
                            deviceDict = device.readData()
                            saveWallboxData(deviceDict, device.getID())
                            
                            if ((device.isCharging() and chargingPossible_local == 1) or (not device.isCharging() and chargingPossible_local == 0)): 
                                successful = True
                                if (chargingPossible_local == 1):
                                    log.info(f"Successfully started: {deviceDict['chargingpower']}W, ID: {device.getID()}")
                                    device.setActiveChargingSession(True)
                                else:
                                    log.info(f"Successfully stopped: ID {device.getID()}")
                                    device.setActiveChargingSession(False)
                                break

                        if (controlEnabled == 0):
                            # leave the device loop without any further device access or mode change,
                            # the next cycle runs the 1 -> 0 hand-over
                            break

                        if not successful:
                            if device.isActiveChargingSession() or chargingPossible_local == 1:
                                # Either a session already existed or charging is wanted by the current mode (e.g. just woke up from DISABLED)
                                any_box_charging = any(d.isCharging() for d in devices)
                                if not any_box_charging and device.isActiveChargingSession():
                                    log.info(f"Failed to restart charge on ID {device.getID()}. Assuming vehicle is full. Disabling.")
                                    if (chargemode != chargemanagercommon.DISABLED_MODE):
                                        chargemanagercommon.setChargemode(chargemanagercommon.DISABLED_MODE)
                                        device.setCharging(chargePowerValue, False)
                                        device.setActiveChargingSession(False)
                                        time.sleep(10)
                                else:
                                    log.info(f"ID {device.getID()}: Start attempt unsuccessful, but charging is requested (chargingPossible=1). Keeping active/retrying next cycle.")
                            else:
                                # The box never had a session and charging is not wanted -> no car connected
                                log.debug(f"ID {device.getID()}: Kein Fahrzeug erkannt, Startversuch wie erwartet erfolglos.")

                    device.setRetryCount(0)
                
                # 6. OFFLINE HANDLING
                else:
                    if not device.is_locked():
                        count = device.getRetryCount() + 1
                        device.setRetryCount(count)
                        
                        if (device.getRetryCount() == 3):
                            device.setActiveChargingSession(False)
                            any_box_charging = any(d.isCharging() for d in devices)

                            if not any_box_charging:
                                if (chargemanagercommon.getChargemode() != chargemanagercommon.DISABLED_MODE):
                                    chargemanagercommon.setWallboxDisconnected(device.getID())
                                    chargemanagercommon.setChargemode(chargemanagercommon.DISABLED_MODE)
                                    for d in devices:
                                        d.set_locked(False)
                                    time.sleep(4)
                                    log.info(f"No wallboxes active. ID {device.getID()} is offline. System DISABLED.")
                            else:
                                device.setRetryCount(2)

                    elif (device.getRetryCount() > 3):
                        device.setRetryCount(4)
                        time.sleep(3)

            if (controlEnabled == 0):
                # cycle aborted by the switch: no chargelog entry, the next cycle runs the 1 -> 0 hand-over
                time.sleep(READ_WRITE_INTERVAL_SEC)
                continue

            # --- 7. CONSOLIDATED LOGGING (ONCE PER CYCLE) ---
            # This writes exactly one entry into chargelog representing the whole system.
            con_log = chargemanagercommon.getDBConnection()
            try:
                cur_log = con_log.cursor()
                timestamp = datetime.now(tz)
                # TO-DO REFACTORING: 
                # chargingPossible is a problem in this condition if car is full and sun is shining / need to think about a better way for this tracking
                cur_log.execute("INSERT INTO 'chargelog' (timestamp,currentChargingPower,chargingPossible) VALUES ('"+ str(timestamp) + "',"  + str(total_cycle_charging_power) + "," + str(chargingPossible_global) + ")")

                con_log.commit()
                cur_log.close()
            except:
                log.error(f"Error writing to consolidated chargelog: {traceback.format_exc()}")
            finally:
                con_log.close()

            time.sleep(READ_WRITE_INTERVAL_SEC)
            
        except KeyboardInterrupt:
            log.info("Manager stopped by user.")
            break
        except Exception:
            log.error(f"Critical error in main loop: {traceback.format_exc()}")

if __name__ == "__main__":
    main()