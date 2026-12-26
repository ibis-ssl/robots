"""Read-only Atlas Sub ESC diagnostics via ST-Link UART. No motor commands."""

import argparse
import configparser
import json
import re
import sys
import time
from pathlib import Path
import serial
from serial.tools import list_ports
from check_4way import exchange


def choose_port(port):
    if port:
        return port
    found = [
        x.device for x in list_ports.comports() if (x.vid, x.pid) == (0x0483, 0x3754)
    ]
    if len(found) != 1:
        raise ValueError("Specify --port COM167 (ST-Link VCP)")
    return found[0]


def check(port, count):
    def ask(op, addr=0):
        return exchange(port, op, addr, verbose=False)

    protocol = ask(0x31)
    try:
        name = ask(0x32)
        version = ask(0x33)
        if protocol != bytes([108]) or name != b"4wARm328P16" or len(version) != 2:
            raise ValueError("Unexpected 4way interface")
        identity = ask(0x37)
        if len(identity) != 4 or identity[3] != 4:
            raise ValueError("Expected one ARM ESC")
        result = dict(
            port=port.port,
            interface=name.decode(),
            protocol=protocol[0],
            adapter_version=100 * version[0] + version[1],
            esc_id=identity.hex(" "),
            signature=f"0x{int.from_bytes(identity[:2], 'little'):04X}",
        )
        ask(0x30)
        elapsed = []
        for _ in range(count):
            start = time.monotonic()
            page = ask(0x3A, 0x7C00)
            if len(page) != 256:
                raise ValueError("Incomplete settings read")
            elapsed.append(round(1000 * (time.monotonic() - start), 1))
        result.update(
            alive=True,
            reads=len(elapsed),
            page_bytes=256 if elapsed else None,
            crc_ok=True,
            read_ms=elapsed,
        )
        return result
    finally:
        ask(0x34)


def samples(lines):
    pwm = None
    for raw in lines:
        text = raw.decode("ascii", "ignore").strip()
        v = {k: int(n) for k, n in re.findall(r"\b([A-Za-z0-9]+)=(-?\d+)", text)}
        if text.startswith("Atlas "):
            pwm = v if {"us", "mV", "sw5", "cmd", "ball"} <= v.keys() else None
        if (
            text.startswith("ESC ")
            and pwm
            and {"fresh", "crc", "eRPM", "T", "cV", "cA", "mAh"} <= v.keys()
        ):
            fresh = bool(v["fresh"])
            yield dict(
                pwm_us=pwm["us"],
                battery_V=pwm["mV"] / 1000,
                button=bool(pwm["sw5"]),
                command=bool(pwm["cmd"]),
                ball=bool(pwm["ball"]),
                fresh=fresh,
                crc_errors=v["crc"],
                eRPM=v["eRPM"] if fresh else None,
                temperature_C=v["T"] if fresh else None,
                esc_V=v["cV"] / 100 if fresh else None,
                esc_A=v["cA"] / 100 if fresh else None,
                mAh=v["mAh"] if fresh else None,
            )
            pwm = None


def monitor(lines, as_json):
    seen = fresh = 0
    for row in samples(lines):
        seen += 1
        fresh += int(row["fresh"])
        if as_json:
            print(json.dumps(row), flush=True)
        else:
            suffix = (
                "{eRPM} eRPM  {temperature_C} C  {esc_V:.2f} V  {esc_A:.2f} A".format(
                    **row
                )
                if row["fresh"]
                else "TLM stale"
            )
            print(
                "PWM {pwm_us} us  battery {battery_V:.2f} V  SW5={button}  CAN={command}  ball={ball}  CRCerr={crc_errors}  ".format(
                    **row
                )
                + suffix,
                flush=True,
            )
    if not seen:
        raise RuntimeError(
            "No normal-mode UART records. Power on with both buttons released."
        )
    if not fresh:
        raise RuntimeError("No fresh ESC telemetry")


def profile(file):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(file.read_bytes().decode("utf-8-sig", errors="replace"))
    sec = cfg["ESC0"]
    pwm = [
        sec.getint("Eep_Pgm_Ppm_" + name + "_Throttle")
        for name in ("Min", "Center", "Max")
    ]
    return dict(
        source=str(file),
        layout=sec["Eep_ESC_Layout"],
        fw_main=sec.getint("Eep_FW_Main_Revision"),
        fw_sub_raw=sec.getint("Eep_FW_Sub_Revision"),
        direction_code=sec.getint("Eep_Pgm_Direction"),
        pwm_us=pwm,
        auto_tlm=sec.getint("Eep_Pgm_Auto_Tlm_Mode"),
        pwm_kHz=[sec.getint("Eep_Pgm_Pwm_Frequency_" + k) for k in ("Lo", "Hi")],
        atlas_pwm_match=pwm == [900, 1500, 2100]
        and sec.getint("Eep_Pgm_Direction") == 4,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action, helptext in [
        ("info", "4way identification and alive"),
        ("check", "4way settings read with CRC"),
        ("monitor", "Receive normal-mode telemetry"),
        ("profile", "Inspect a saved BLHeliSuite32 INI"),
    ]:
        p = sub.add_parser(action, help=helptext)
        p.add_argument("--json", action="store_true")
        if action == "profile":
            p.add_argument("file", type=Path)
        else:
            p.add_argument("--port")
        if action == "check":
            p.add_argument("--count", type=int, default=3)
        if action == "monitor":
            p.add_argument("--seconds", type=float, default=5)
            p.add_argument("--replay", type=Path)
    a = parser.parse_args()
    if a.action == "profile":
        result = profile(a.file)
    elif a.action == "monitor":
        if a.replay:
            with a.replay.open("rb") as f:
                monitor(f, a.json)
        else:
            if not 0 < a.seconds <= 86400:
                parser.error("0 < seconds <= 86400")
            with serial.Serial(choose_port(a.port), 2000000, timeout=0.2) as port:
                deadline = time.monotonic() + a.seconds

                def stream():
                    while time.monotonic() < deadline:
                        yield port.read_until(b"\n", 512)

                monitor(stream(), a.json)
        return
    else:
        if a.action == "check" and not 1 <= a.count <= 100:
            parser.error("1 <= count <= 100")
        with serial.Serial(
            choose_port(a.port), 38400, timeout=0.75, write_timeout=0.5
        ) as port:
            port.reset_input_buffer()
            result = check(port, a.count if a.action == "check" else 0)
    if a.json:
        print(json.dumps(result))
    else:
        for k, v in result.items():
            if v is not None and v != []:
                print(f"{k:18} {v}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, configparser.Error) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
