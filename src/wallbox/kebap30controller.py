import logging
import socket
import time
import chargemanagercommon
from wallbox.base import WallboxBase
from pymodbus.client import ModbusTcpClient

logging.getLogger("pymodbus").setLevel(logging.CRITICAL)
log = logging.getLogger(__name__)

class Kebap30Controller(WallboxBase):
    """
    Controller for KEBA P30 wallboxes using a hybrid Modbus/UDP approach.
    Modbus (TCP 502) is used for reading precise telemetry data.
    UDP (7090) is used for control commands (start/stop/current) due to lower latency.
    """
    ID = 3
    UNIT_ID = 255
    UDP_PORT = 7090

    def __init__(self):
        """
        Initialise the controller state.

        Parameters: none (settings come from chargemanagercommon).
        Side effects: reads settings (IP, phases); no network access.
        _plug_read_failed does the same for the plug register (US-13).
        Safety: _last_is_charging starts as False (was True). Without a readable status
        register there is no proof of charging, and a True start value made a box without
        a vehicle look like it was charging (phantom charging, wrong auto-switch to SLOW).
        _status_read_failed tracks the status register error state to log only on change.
        _release_logged limits the release info log to once per vehicle absence (US-15).
        """
        self.ip_address = None
        self.max_phases = 2
        self.retryCount = 0
        self.activeChargingSession = False
        self.locked = False
        self.last_set_limit_a = 0
        self.available = 0
        # Start as "not charging": without a readable status register there is no proof of charging.
        self._last_is_charging = False
        self._status_read_failed = False
        self._plug_read_failed = False
        self._release_logged = False
        self.last_data = self._get_empty_data()
        self.low_power_count = 0
        self.last_valid_power = 0
        self._charging_requested = False
        self._session_active = False
        self.readSettings()

    def readSettings(self):
        if chargemanagercommon.KEBAP30_SETTINGS_DIRTY:
            self.ip_address = chargemanagercommon.getSetting(chargemanagercommon.KEBAP30IP)
            self.max_phases = int(chargemanagercommon.getSetting(chargemanagercommon.CHARGINGPHASES))
            chargemanagercommon.KEBAP30_SETTINGS_DIRTY = False

        if not self.ip_address or self.ip_address == "0.0.0.0":
            self.ip_address = "192.168.178.153"

    def _smooth_power(self, new_raw_watt):
        alpha = 0.3

        diff = abs(new_raw_watt - self.last_valid_power)

        if diff > 800:
            alpha = 0.8

        if self.last_valid_power == 0 and new_raw_watt > 0:
            return int(round(new_raw_watt / 100.0) * 100)

        smoothed = (alpha * new_raw_watt) + ((1 - alpha) * self.last_valid_power)
        return int(round(smoothed / 100.0) * 100)

    def _handle_offline(self):
        """Reset internal state when connection is lost. Cable is considered pulled."""
        self.available = 0
        # Forget stale values: a remembered power or charging flag would make the box look
        # like it is charging after reconnect (the smoothing would turn 0 W into 700 W).
        self.last_valid_power = 0
        self._last_is_charging = False
        self._session_active = False
        self._charging_requested = False
        self.last_data.update({
            "isconnected": 0, "ischarging": 0, "chargingpower": 0
        })

    def readData(self):
        """
        Fetches telemetry from the wallbox.
        NOTE: Modbus registers may be locked/empty if the user has not
        authenticated via RFID or if the vehicle is not yet handshake-ready.

        Returns the telemetry dict (chargingpower [W], phases, ischarging, isconnected, ...).
        Side effects: opens/closes a Modbus TCP connection (port 502), sleeps 0.8 s per
        register, updates the internal charging state, logs a warning when the status
        register read starts/stops failing.

        Changes (US-12): the state is read from register 1000 (count=2, 32 bit), because the
        box does not answer on odd addresses. Only measured power decides "charging"; the
        estimate is a display value for state 3 only. A failed status read means "not
        charging". State 1 (no vehicle) forces 0 W and clears the smoothed power, and a
        failed power read clears it too, so stale values never fake a charge.
        Changes (US-13): if no vehicle is plugged in, the box is reported as not available
        (via _handle_offline at the end), so the manager's existing offline path (3 cycles)
        switches to DISABLED instead of retrying ena 1 forever. "No vehicle" requires all of:
        state not 2/3, measured power <= 500 W, plug register 1004 readable and bit 2
        (vehicle) not set. Status 1 alone is not enough because it also means "locked by
        ena 0 with a car plugged in" (would deadlock the next start). The plug register is
        read only when the state is not 2/3 or was unreadable (saves 0.8 s per poll).
        A failed plug read means "unknown": the box stays available; a warning is logged
        only when the error state changes.
        Changes (US-15): if status AND power register fail in the same poll, the charging state
        is left unchanged (no measurement, no change), so a due pause is neither skipped nor
        reported as successful. Every poll that proves "no vehicle" with status AND plug
        register successfully read releases the box again (_release_box, UDP), because a pause
        leaves it locked by ena 0 and a new car must be able to charge. Read or connection
        errors never release (availability per US-13 is unaffected by this).
        Safety: current limits (6-32 A) are enforced in setCharging and untouched here.
        """
        self.readSettings()
        client = ModbusTcpClient(self.ip_address, port=502, timeout=3)

        real_power = 0
        keba_state = 0

        try:
            if client.connect():
                self.available = 1
                self.last_data["isconnected"] = 1

                # Fetch Charge State (Register 1000, 32 bit, read with count=2 like the power register).
                # The box does not answer on odd addresses such as 1001 (13 s timeout per read), so the
                # state must be read from the even address 1000 as a 32-bit value.
                # NOTE: pymodbus >= 3.10 expects "device_id"; the old "slave" keyword raises a TypeError
                # (which the except below would silently swallow, so no register value would ever arrive).
                # Individual try blocks are used because certain firmware versions
                # or lack of RFID auth can cause register read errors.
                status_ok = False
                try:
                    res_s = client.read_holding_registers(1000, count=2, device_id=self.UNIT_ID)
                    time.sleep(0.8)
                    if res_s and not res_s.isError():
                        keba_state = (res_s.registers[0] << 16) | res_s.registers[1]
                        status_ok = True
                except Exception:
                    log.debug("KEBA: Status register 1000 inaccessible (possibly locked by RFID)")
                # Warn only when the failure state changes, otherwise every poll would flood the log.
                # A failed read leaves keba_state at 0, i.e. "not charging".
                if not status_ok and not self._status_read_failed:
                    log.warning("KEBA: Status register 1000 could not be read, treating state as not charging")
                elif status_ok and self._status_read_failed:
                    log.warning("KEBA: Status register 1000 readable again")
                self._status_read_failed = not status_ok

                # Fetch Active Power (Register 1020, 32-bit value in mW).
                power_ok = False
                try:
                    res_p = client.read_holding_registers(1020, count=2, device_id=self.UNIT_ID)
                    time.sleep(0.8)
                    if res_p and not res_p.isError():
                        power_mw = (res_p.registers[0] << 16) | res_p.registers[1]
                        raw_watt = int(power_mw / 1000)
                        self.last_valid_power = self._smooth_power(raw_watt)
                        power_ok = True
                    else:
                        self.last_valid_power = 0
                except Exception:
                    # Do not keep the old value: stale power would keep reporting "charging".
                    self.last_valid_power = 0
                    log.debug("KEBA: Power register 1020 inaccessible")

                # State 1 means no vehicle: no power can flow, so drop any smoothing residue
                # immediately instead of letting it decay slowly above the 500 W threshold.
                if keba_state == 1:
                    self.last_valid_power = 0

                # Fetch Plug State (Register 1004, 32 bit) to detect a missing vehicle. Bit 2 (value 4)
                # means "plugged in at the vehicle" (5/7); 0/1/3 mean no vehicle. Skipped for state 2/3
                # because a vehicle is certainly present there. A read error means "unknown".
                no_vehicle = False
                plug_ok = False
                if keba_state not in (2, 3):
                    try:
                        res_k = client.read_holding_registers(1004, count=2, device_id=self.UNIT_ID)
                        time.sleep(0.8)
                        if res_k and not res_k.isError():
                            plug_value = (res_k.registers[0] << 16) | res_k.registers[1]
                            plug_ok = True
                            no_vehicle = not (plug_value & 4) and self.last_valid_power <= 500
                    except Exception:
                        log.debug("KEBA: Plug register 1004 inaccessible")
                    # Warn only on change of the error state to avoid flooding the log.
                    if not plug_ok and not self._plug_read_failed:
                        log.warning("KEBA: Plug register 1004 could not be read, assuming vehicle present")
                    elif plug_ok and self._plug_read_failed:
                        log.warning("KEBA: Plug register 1004 readable again")
                    self._plug_read_failed = not plug_ok

                # A vehicle is proven present: the next absence may log its release again.
                # An unreadable plug register proves nothing and keeps the flag.
                if keba_state in (2, 3) or (plug_ok and not no_vehicle):
                    self._release_logged = False

                # Only the measured power drives the charging decision and phase detection.
                real_power = self.last_valid_power
                display_power = real_power

                # Display-only estimate: if the box reports state 3 (charging) but no power via Modbus
                # (e.g. RFID lock or register gap), show voltage * current * phases so the frontend does
                # not show 0 W. It must never feed isCharging(), the success check or phase detection,
                # otherwise a box without a vehicle would be reported as charging (phantom charging).
                if keba_state == 3 and real_power <= 50 and (self._charging_requested or self.activeChargingSession) and self.last_set_limit_a >= 6:
                    estimated_phases = getattr(self, 'max_phases', 1)
                    display_power = int(230 * self.last_set_limit_a * estimated_phases)
                    log.debug(f"KEBA: Modbus power register is 0W, displaying estimated {display_power}W based on {self.last_set_limit_a}A and {estimated_phases} phases")

                # Plausibility check with debounce.
                # If real power is flowing we trust that over any status register, except state 1
                # (no vehicle), where the power was already forced to 0 above.
                # This bypasses laggy status register updates or RFID-locked status bits.
                if real_power > 500:
                    self.low_power_count = 0
                    if hasattr(self, '_handshake_counter'):
                        self._handshake_counter = 0
                    self._last_is_charging = True
                # Without status and power there is no measurement at all, so keep the last charging
                # state: assuming "not charging" would skip a due pause or fake a successful one.
                elif status_ok or power_ok:
                    self.low_power_count += 1
                    if self.low_power_count >= 2:
                        if keba_state == 3:
                            # Box reports active charging state
                            if hasattr(self, '_handshake_counter'):
                                self._handshake_counter = 0
                            self._last_is_charging = True
                        elif keba_state == 2 and (self.activeChargingSession or self._charging_requested):
                            # Handshake or ramp-up phase during an active control request.
                            # We give the vehicle time to ramp up, but prevent an infinite loop 
                            # if no car is physically plugged in.
                            if not hasattr(self, '_handshake_counter'):
                                self._handshake_counter = 0
                            
                            self._handshake_counter += 1
                            if self._handshake_counter > 6:  # Timeout after ~20-25 seconds without actual power draw
                                log.debug("KEBA: Handshake timeout in state 2 (No vehicle drawing power). Stopping request loop.")
                                self._last_is_charging = False
                                self._charging_requested = False
                                self._handshake_counter = 0
                            else:
                                self._last_is_charging = True
                        else:
                            if hasattr(self, '_handshake_counter'):
                                self._handshake_counter = 0
                            # State 1 (not connected) or state 2 with no active request
                            self._last_is_charging = False
                            # Cable has been physically removed while box stayed online
                            if keba_state == 1:
                                self._session_active = False
                                self._charging_requested = False
                    # else: debounce phase, keep the previous value instead of assuming "charging".

                # Robust phase detection.
                # Guard against division by zero: skip calculation if no current is set.
                detected_phases = 1
                if self._last_is_charging and self.last_set_limit_a >= 6:
                    # Power / (Voltage * Amps). Using 225V as a slightly lower base
                    # makes detection more robust against under-voltage.
                    calc_phases = real_power / (225 * self.last_set_limit_a)
                    detected_phases = int(round(calc_phases))
                    detected_phases = max(1, min(self.max_phases, detected_phases))

                self.last_data.update({
                    "chargingpower": max(0, display_power),
                    "phases": int(detected_phases),
                    "ischarging": 1 if self._last_is_charging else 0,
                    "chargingcurrent": int(self.last_set_limit_a),
                    "temperature": 0,
                    "errorcode": 0
                })

                # No vehicle for sure: report the box as unavailable so the manager's existing offline
                # path (3 cycles -> DISABLED) applies. Done last so it overrides the values set above
                # and also resets session/request flags (the next start sends ena 1 again).
                if no_vehicle:
                    self._handle_offline()
                    # Undo a previous pause (ena 0), otherwise the next car could not charge. Unlocking
                    # needs a fully successful reading: with an unreadable status register, do nothing.
                    if status_ok:
                        self._release_box()
            else:
                self._handle_offline()

        except Exception as e:
            log.debug(f"KEBA Connection Error: {e}")
            self._handle_offline()
        finally:
            client.close()

        return self.last_data

    def _release_box(self):
        """
        Unlock the box while no vehicle is plugged in, so that plugging in starts charging.

        A pause is sent as ena 0, which locks the box for any vehicle. This sends ena 1 and,
        0.6 s later, curr 6000 (6000 mA = 6 A, the minimum) via UDP. It is repeated on every
        poll without a vehicle, which survives lost datagrams and restarts of the service or
        the box without any remembered state.

        Parameters: none. Returns: None.
        Side effects: sends two UDP datagrams (port 7090), sleeps 0.6 s, sets last_set_limit_a
        to 0 A so the manager sends its own current to the next car. Session and request flags
        are not touched (_handle_offline already cleared them). Send errors are logged, not
        raised, so the telemetry poll is never aborted.
        Safety: only call this when status and plug register were both read successfully and
        prove that no vehicle is connected; a plugged car would otherwise resume charging from
        the grid.
        """
        # Set first: even if sending fails, a stale level must not suppress the next setpoint.
        self.last_set_limit_a = 0
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(2.0)
            sock.sendto(b"ena 1", (self.ip_address, self.UDP_PORT))
            time.sleep(0.6)
            # Limit the released box to the minimum current, not to the last (maybe higher) setpoint.
            sock.sendto(b"curr 6000", (self.ip_address, self.UDP_PORT))
            if not self._release_logged:
                log.info("KEBA ID 3: No vehicle, box released (ena 1, curr 6000).")
                self._release_logged = True
        except Exception as e:
            log.error(f"KEBA UDP release failed: {e}")
        finally:
            if sock:
                sock.close()

    def setCharging(self, currentValue, startCharging):
        """
        Sends control commands via UDP (Port 7090).
        UDP is generally faster and often accepted even if Modbus is currently locked.

        Parameters: currentValue - charging current in A, clamped to 6..32 A (ignored for a
        pause); startCharging - True to start or adjust charging, False to pause/stop.
        Returns: {"errorcode": 0} sent, 1 box not available, 2 sending failed.
        Side effects: sends UDP datagrams, updates the current limit and the session/request
        flags; a pause also restarts the power smoothing.

        Pause and stop are the same command, ena 0. curr 0 is not used: after curr 0 the box's
        "Curr user" changed from 15000 to 6000 mA, which suggests it limits to 6 A instead of
        pausing. The power drawn could not be measured then, because the box was locked.
        ena 1 is sent before curr when no session is open or the box is not charging, so a
        paused box starts again and a lost ena 1 datagram is repeated by the next retry.
        The box runs without RFID authorisation; resuming on an RFID-protected box after
        ena 0 is untested.
        Safety: ena 0 is what keeps grid power from being drawn; a lost datagram shows up as
        still measured power, and the manager sends the stop again.
        """
        if not self.isAvailable():
            return {"errorcode": 1}

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(2.0)
        try:
            target_a = int(round(float(currentValue)))
            target_a = max(6, min(32, target_a))
            # ... inside setCharging ...
            if startCharging:
                # Not charging can mean the box is still locked (lost ena 1); sending it twice is harmless.
                if not self._session_active or not self._last_is_charging:
                    log.info(f"KEBA ID 3: Sending ENA 1 and Initial Current {target_a}A")
                    sock.sendto(b"ena 1", (self.ip_address, self.UDP_PORT))
                    time.sleep(0.6)
                    # CHANGED: use curr instead of currtime, no trailing " 0"
                    sock.sendto(f"curr {target_a * 1000}".encode(), (self.ip_address, self.UDP_PORT))
                    self._session_active = True
                else:
                    log.info(f"KEBA ID 3: Sending adjustment to {target_a}A via UDP.")
                    # CHANGED: use curr instead of currtime, no trailing " 0"
                    sock.sendto(f"curr {target_a * 1000}".encode(), (self.ip_address, self.UDP_PORT))
                
                try:
                    response, _ = sock.recvfrom(512)
                    log.debug(f"KEBA UDP response: {response.decode()}")
                except socket.timeout:
                    # The box answers only to port 7090 (not to our ephemeral port), so a timeout is the
                    # normal case and the command still arrives; a warning would only flood the log.
                    log.debug("KEBA: No UDP response received (timeout) - Command was still sent")

                self.last_set_limit_a = target_a
                self._charging_requested = True
            else:
                # ena 0 locks the box; no curr 0 before it, that would only change the user limit.
                sock.sendto(b"ena 0", (self.ip_address, self.UDP_PORT))
                self.last_set_limit_a = 0
                self._charging_requested = False
                self._session_active = False
                # Restart the smoothing so the next poll takes the raw value; the decaying average
                # would stay above 500 W for several polls and make the pause look failed.
                self.last_valid_power = 0
                log.info("KEBA ID 3: Pause/stop via ena 0.")
            return {"errorcode": 0}

        except Exception as e:
            log.error(f"KEBA UDP Command failed: {e}")
            return {"errorcode": 2}
        finally:
            sock.close()

    def _get_empty_data(self):
        return {
            "chargingpower": 0, "phases": 1, "errorcode": 0,
            "isconnected": 0, "ischarging": 0, "chargingcurrent": 0, "temperature": 0
        }

    # Framework interface methods
    def getID(self): return self.ID
    def isCharging(self): return self._last_is_charging
    def getChargingLevel(self): return self.last_set_limit_a
    def isAvailable(self): return self.available > 0
    def getRetryCount(self): return self.retryCount
    def setRetryCount(self, count): self.retryCount = count
    def isActiveChargingSession(self): return self.activeChargingSession
    def setActiveChargingSession(self, status: bool): self.activeChargingSession = status
    def is_locked(self): return self.locked
    def set_locked(self, status: bool): self.locked = status