"""
Read-only diagnostic for the KEBA P30: collects evidence for the phantom-charging analysis.

Hypotheses to confirm or reject (register map from memory of the KEBA Modbus TCP documentation,
NOT verified on this box - the log is meant to verify it):
    H1  Registers are 32-bit values at EVEN addresses (high word first). The service reads
        1001 count=1, i.e. only the low word of 1000.
    H2  1000 = charging state (0 starting, 1 not ready, 2 ready/waiting for vehicle, 3 charging,
        4 error, 5 interrupted). Without a vehicle the box reports 1, even when enabled (ena 1).
    H3  1004 = plug state bit field (bit0 cable at box, bit1 locked at box, bit2 cable at vehicle,
        bit3 locked at vehicle). "vehicle plugged" = plug & 4. Without a vehicle bit2 is 0.
    H4  1020 = active power in mW; without a vehicle it is 0.
    H5  The KEBA answers UDP commands to port 7090 of the sender. The service sends from an
        ephemeral port, which would explain "No UDP response received (timeout)" in its log.
    H6  After the phantom start the box is still enabled ("Enable sys"/"Enable user" = 1 in
        UDP report 2) with "Max curr" = 6000 - that would explain why its display shows charging.

What the script does:
    Each snapshot reads all registers of interest over Modbus TCP (raw words in hex plus decoded
    value), asks the box for UDP reports 1/2/3 (full JSON), and prints a verdict per hypothesis.
    Everything goes to the console and to a log file with timestamps.

Safety:
    The script ONLY READS. It sends no ena/curr/currtime/setenergy command and never changes the box.
    "report 1/2/3" are read-only status queries of the KEBA UDP interface.
    Hardware script: run manually only, never from the automated test suite.

Usage (from the project root, inside the venv; the IP defaults to DEFAULT_IP):
    python tests/manual/kebap30Test.py --note "no vehicle"
    python tests/manual/kebap30Test.py <KEBA-IP> --loop 20 --interval 5 --note "vehicle plugged"

Note: the chargemanager service on the Jetson polls the same box. A "connection closed by remote
host" (WinError 10054) usually means the service is polling at the same moment. The script retries;
if it keeps failing, switch "Control enabled" off in the settings (then the service does not poll).
"""

import argparse
import json
import logging
import socket
import time

import pymodbus
from pymodbus.client import ModbusTcpClient

DEFAULT_IP = "192.168.178.153"
UNIT_ID = 255
MODBUS_PORT = 502
UDP_PORT = 7090

# Pause between two Modbus requests; the production code uses 0.8 s because the KEBA is slow.
REQUEST_PAUSE_SEC = 0.8

# (address, count, name) - assumed map, see module docstring. Odd addresses with count=1 are the
# low words the service reads; they are read on purpose to compare with the 32-bit read (H1).
REGISTERS = [
    (1000, 2, "charging state (32 bit)"),
    (1001, 1, "charging state low word (service read)"),
    (1004, 2, "plug state (32 bit)"),
    (1005, 1, "plug state low word"),
    (1006, 2, "error code"),
    (1008, 2, "current L1 [mA]"),
    (1010, 2, "current L2 [mA]"),
    (1012, 2, "current L3 [mA]"),
    (1020, 2, "active power [mW]"),
    (1040, 2, "voltage U1 [V]"),
    (1042, 2, "voltage U2 [V]"),
    (1044, 2, "voltage U3 [V]"),
    (1100, 2, "max charging current [mA]"),
    (1110, 2, "max supported current [mA]"),
    (1502, 2, "energy of session [0.1 Wh]"),
]

CHARGING_STATES = {
    0: "starting",
    1: "not ready (no vehicle / not enabled)",
    2: "ready, waiting for vehicle",
    3: "charging",
    4: "error",
    5: "interrupted",
}

log = logging.getLogger("keba_check")


def setup_logging(logfile):
    """Log to console and file with timestamps, so the file can be handed over for analysis."""
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(message)s")
    for handler in (logging.StreamHandler(), logging.FileHandler(logfile, encoding="utf-8")):
        handler.setFormatter(fmt)
        log.addHandler(handler)


def read_registers(client, address, count):
    """Read holding registers; returns (list of words, None) or (None, error text).

    Why the TypeError fallback: pymodbus >= 3.10 expects "device_id", older versions "slave".
    A library mismatch must not be mistaken for a box problem.
    """
    try:
        try:
            res = client.read_holding_registers(address, count=count, device_id=UNIT_ID)
        except TypeError:
            res = client.read_holding_registers(address, count=count, slave=UNIT_ID)
    except Exception as e:
        return None, f"EXC {type(e).__name__}: {e}"
    finally:
        time.sleep(REQUEST_PAUSE_SEC)

    if res is None:
        return None, "no response"
    if res.isError():
        return None, f"modbus error: {res}"
    return list(res.registers), None


def to_value(words):
    """Combine words high word first (as kebap30controller.readData does) into one integer."""
    value = 0
    for w in words:
        value = (value << 16) | w
    return value


def describe(address, value):
    """Add a human-readable meaning for the registers where the hypotheses need one."""
    if address in (1000, 1001):
        return CHARGING_STATES.get(value, "unknown")
    if address in (1004, 1005):
        return (f"cable@box={value & 1} locked@box={(value >> 1) & 1} "
                f"cable@vehicle={(value >> 2) & 1} locked@vehicle={(value >> 3) & 1}")
    if address == 1020:
        return f"{value / 1000:.0f} W"
    return ""


def modbus_snapshot(ip, retries):
    """Read all REGISTERS over one connection and log raw and decoded values.

    Retries the whole snapshot because a parallel poll of the service makes the box drop the
    connection (WinError 10054); a single failure says nothing about the registers themselves.
    Returns a dict address -> value (missing on error), empty if every attempt failed.
    """
    for attempt in range(1, retries + 1):
        client = ModbusTcpClient(ip, port=MODBUS_PORT, timeout=3)
        try:
            if not client.connect():
                log.info(f"  modbus attempt {attempt}: connect failed")
                time.sleep(2)
                continue

            values = {}
            dropped = False
            for address, count, name in REGISTERS:
                words, err = read_registers(client, address, count)
                if err:
                    log.info(f"  {address} {name:42s} ERROR {err}")
                    if "10054" in err or "Connection" in err:
                        dropped = True
                        break
                    continue
                value = to_value(words)
                values[address] = value
                raw = " ".join(f"0x{w:04X}" for w in words)
                log.info(f"  {address} {name:42s} raw={raw:15s} value={value:<10d} {describe(address, value)}")

            if dropped:
                log.info(f"  modbus attempt {attempt}: connection dropped by box, retrying")
                time.sleep(2)
                continue
            return values
        finally:
            client.close()

    log.info("  modbus: no successful read; is the service polling right now?")
    return {}


def udp_query(ip, command, bind):
    """Send one read-only UDP report command; returns the parsed JSON dict, raw text or None.

    bind=True sends from port 7090, bind=False from an ephemeral port (comparison for H5).
    """
    label = "port 7090" if bind else "ephemeral"
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(3.0)
    try:
        if bind:
            try:
                sock.bind(("", UDP_PORT))
            except OSError as e:
                log.info(f"  UDP {command!r} from {label}: cannot bind ({e})")
                return None
        sock.sendto(command.encode(), (ip, UDP_PORT))
        data, sender = sock.recvfrom(2048)
        text = data.decode(errors="replace")
        if text.strip() == command:
            # own datagram echoed back (only possible when testing against this PC): not an answer
            log.info(f"  UDP {command!r} from {label}: only own echo from {sender[0]}, ignored")
            return None
        log.info(f"  UDP {command!r} from {label}: {text.strip()}")
        try:
            return json.loads(text)
        except ValueError:
            return text
    except socket.timeout:
        log.info(f"  UDP {command!r} from {label}: no answer (timeout)")
        return None
    except OSError as e:
        # Windows reports an ICMP "port unreachable" as WinError 10054 on UDP sockets; log it as
        # evidence instead of aborting the whole run
        log.info(f"  UDP {command!r} from {label}: error {e}")
        return None
    finally:
        sock.close()


def udp_snapshot(ip):
    """Query reports 1/2/3 from port 7090 and report 2 also from an ephemeral port (H5).

    Returns (report 2 from port 7090, report 2 from ephemeral port).
    """
    udp_query(ip, "report 1", bind=True)
    rep2_bound = udp_query(ip, "report 2", bind=True)
    udp_query(ip, "report 3", bind=True)
    rep2_ephemeral = udp_query(ip, "report 2", bind=False)
    return rep2_bound, rep2_ephemeral


def verdicts(regs, rep2_bound, rep2_ephemeral):
    """Log a short evidence line per hypothesis; the final judgement stays with the reader."""
    log.info("  --- evidence ---")
    if 1000 in regs and 1001 in regs:
        log.info(f"  H1 32-bit 1000={regs[1000]} vs low word 1001={regs[1001]} -> "
                 f"{'consistent' if regs[1000] == regs[1001] else 'DIFFERENT'}")
    if 1000 in regs:
        log.info(f"  H2 charging state = {regs[1000]} ({CHARGING_STATES.get(regs[1000], 'unknown')})")
    if 1004 in regs:
        log.info(f"  H3 plug state = {regs[1004]}, vehicle plugged = {bool(regs[1004] & 4)}")
    if 1020 in regs:
        log.info(f"  H4 active power = {regs[1020] / 1000:.0f} W")
    log.info(f"  H5 report 2 answered: port 7090={rep2_bound is not None}, "
             f"ephemeral={rep2_ephemeral is not None}")
    rep = rep2_bound if isinstance(rep2_bound, dict) else rep2_ephemeral
    if isinstance(rep, dict):
        log.info(f"  H6 UDP State={rep.get('State')} Plug={rep.get('Plug')} "
                 f"Enable sys={rep.get('Enable sys')} Enable user={rep.get('Enable user')} "
                 f"Max curr={rep.get('Max curr')} Curr user={rep.get('Curr user')}")
    else:
        log.info("  H6 no UDP report 2 available")


def main():
    """Parse the arguments and run one or more read-only snapshots."""
    parser = argparse.ArgumentParser(description="Read-only KEBA P30 register check")
    parser.add_argument("ip", nargs="?", default=DEFAULT_IP, help=f"IP address of the KEBA (default {DEFAULT_IP})")
    parser.add_argument("--loop", type=int, default=1, help="number of snapshots (default 1)")
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between snapshots")
    parser.add_argument("--retries", type=int, default=5, help="connection retries per snapshot")
    parser.add_argument("--note", default="", help="situation, e.g. 'no vehicle' or 'vehicle plugged'")
    parser.add_argument("--log", default="kebap30Test.log", help="log file (appended)")
    parser.add_argument("--no-udp", action="store_true", help="skip the UDP reports")
    args = parser.parse_args()

    setup_logging(args.log)
    log.info(f"=== KEBA read-only check {args.ip}, unit id {UNIT_ID}, pymodbus {pymodbus.__version__}, "
             f"note: {args.note or '-'} ===")
    for i in range(args.loop):
        log.info(f"--- snapshot {i + 1}/{args.loop} ---")
        regs = modbus_snapshot(args.ip, args.retries)
        rep2_bound, rep2_ephemeral = (None, None) if args.no_udp else udp_snapshot(args.ip)
        verdicts(regs, rep2_bound, rep2_ephemeral)
        if i < args.loop - 1:
            time.sleep(args.interval)
    log.info("=== end ===")


if __name__ == "__main__":
    main()
