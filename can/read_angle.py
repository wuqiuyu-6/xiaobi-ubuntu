#!/usr/bin/env python3
"""Read DM4310 angles through the Damiao DM-USB2FDCAN adapter, officially.

Uses the DM_Device SDK (the same C library Damiao's own tools use) through the
`motorbridge` Python wheel. That SDK speaks the adapter's private protocol, so
we never have to reverse-engineer it and we never guess frames.

Read-only: this tool does not enable, disable, zero or command any motor.
Two feedback modes:

  passive (default)  never transmits; decodes whatever the bus already carries
                     (the CtrBoard commanding the motors at 100 Hz is enough)
  --query            sends a Damiao state query so a bench motor answers even
                     when nothing else is driving the bus; this is a CAN frame,
                     but it only asks for state, it does not command motion

Examples:
    python3 can/read_angle.py --list
    python3 can/read_angle.py --motor 0
    python3 can/read_angle.py --all --duration 10
    python3 can/read_angle.py --motor 0 --query      # nothing else on the bus

Setup and permissions: can/README.md.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# motorbridge is vendored so the system Python stays untouched.
VENDOR = ROOT / "vendor"
if VENDOR.is_dir():
    sys.path.insert(0, str(VENDOR))

# Point the SDK at the bundled DM_Device runtime unless the user overrides it.
_LIB_NAME = "dm_device.dll" if sys.platform.startswith("win") else "libdm_device.so"
LIB = HERE / "lib" / _LIB_NAME
if sys.platform.startswith("win") and LIB.parent.is_dir():
    # dm_device.dll delay-loads libusb-1.0.dll that sits next to it. Windows
    # resolves that dependency through PATH (os.add_dll_directory alone does
    # not cover a delay-load), so hand it the directory explicitly.
    os.add_dll_directory(str(LIB.parent))
    os.environ["PATH"] = str(LIB.parent) + os.pathsep + os.environ.get("PATH", "")
if LIB.exists() and "MOTOR_DM_DEVICE_LIB" not in os.environ:
    os.environ["MOTOR_DM_DEVICE_LIB"] = str(LIB)

RAD2DEG = 180.0 / 3.14159265358979323846

def parse_fixed(text):
    """Parse "5=-1.5455" / "4=0.03,5=-1.5455" into {axis_index: angle}."""
    fixed = {}
    if not text:
        return fixed
    for chunk in str(text).split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        axis_text, value_text = chunk.split("=")
        axis, value = int(axis_text), float(value_text)
        if not 0 <= axis <= 5:
            raise ValueError(f"axis {axis} out of range 0..5")
        fixed[axis] = value
    return fixed



def axis_name(motor_id: int) -> str:
    """CAN id 1..6 -> URDF joint name J0..J5 (the models/ naming)."""
    return f"J{motor_id - 1}" if 1 <= motor_id <= 6 else "?"

DEFAULT_MODEL = "4310"


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Read Damiao motor angles via DM_Device SDK (read-only).",
    )
    p.add_argument("--list", action="store_true", help="check that the SDK sees the adapter")
    p.add_argument("--motor", type=int, default=0,
                   help="axis 0..5 -> CAN id 0x01..0x06 / feedback 0x11..0x16")
    p.add_argument("--id", type=lambda v: int(v, 0), default=None,
                   help="CAN id directly, e.g. --id 0x04 (overrides --motor)")
    p.add_argument("--all", action="store_true", help="read all six axes")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"Damiao model (default {DEFAULT_MODEL})")
    p.add_argument("--device", default="usb2canfd",
                   help="usb2canfd (single) or usb2canfd-dual")
    p.add_argument("--channel", default="0", help="physical channel of the adapter")
    p.add_argument("--scan", action="store_true",
                   help="probe every CAN id 1..N and report which motors answer")
    p.add_argument("--scan-max", type=int, default=8, help="highest id to probe (default 8)")
    p.add_argument("--query", action="store_true",
                   help="actively request state (needed when nothing else drives the bus)")
    p.add_argument("--rate", type=float, default=10.0, help="max display lines/s per axis")
    p.add_argument("--query-hz", type=float, default=50.0,
                   help="per-axis state queries per second in --query mode (default 50)")
    p.add_argument("--duration", type=float, default=0.0, help="stop after N seconds")
    p.add_argument("--csv", type=Path, default=None, help="append samples to CSV")
    p.add_argument("--gravity", action="store_true",
                   help="also evaluate the firmware gravity model on the live angle")
    p.add_argument("--fill", default="0,0,0,0,0,0",
                   help="encoder angles for axes without live data (default all 0)")
    p.add_argument("--gravity-lib", default=None,
                   help="path to libgravity.so (default gravity/build/libgravity.so)")
    p.add_argument("--fixed", default="",
                   help="axes with no feedback, frozen at a given angle: "
                        '"5=-1.5455" or "4=0.03,5=-1.5455"')
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)

    try:
        from motorbridge import CallError, Controller
    except Exception as exc:  # pragma: no cover - environment dependent
        print(f"cannot import motorbridge: {exc}", file=sys.stderr)
        print("the vendored wheel targets CPython 3.12 x86_64; reinstall with:", file=sys.stderr)
        print("  pip install --target vendor motorbridge", file=sys.stderr)
        return 2

    if args.list:
        try:
            ctrl = Controller.from_dm_device(args.device, args.channel)
        except CallError as exc:
            print(f"adapter not usable: {exc}", file=sys.stderr)
            print("libdm_device reaches the device through libusb, so it needs:", file=sys.stderr)
            print('  SUBSYSTEM=="usb", ATTR{idVendor}=="34b7", MODE="0666"', file=sys.stderr)
            print("in /etc/udev/rules.d/, then: sudo udevadm control --reload-rules && "
                  "sudo udevadm trigger", file=sys.stderr)
            return 2
        print("adapter opened:", args.device, "channel", args.channel)
        ctrl.close()
        return 0

    try:
        fixed = parse_fixed(args.fixed)
    except ValueError as exc:
        print(f"--fixed: {exc}", file=sys.stderr)
        return 1

    if args.id is not None:
        if not 1 <= args.id <= 0x7F:
            print("--id must be a CAN id like 0x04", file=sys.stderr)
            return 1
        targets = [args.id]
    elif args.all:
        targets = list(range(1, 7))
    else:
        if not 0 <= args.motor <= 5:
            print("--motor must be 0..5 (or use --id)", file=sys.stderr)
            return 1
        targets = [args.motor + 1]

    csv_handle = None
    writer = None
    if args.csv is not None:
        need_header = not args.csv.exists() or args.csv.stat().st_size == 0
        csv_handle = args.csv.open("a", newline="")
        writer = csv.writer(csv_handle)
        if need_header:
            header = ["time_s", "can_id", "pos_rad", "vel_rad_s", "tor_nm",
                      "t_mos_c", "t_rotor_c", "status", "fault", "age_s"]
            if args.gravity:
                header.append("tau_gravity_nm")
            writer.writerow(header)

    try:
        ctrl = Controller.from_dm_device(args.device, args.channel)
    except CallError as exc:
        print(f"cannot open adapter: {exc}", file=sys.stderr)
        print("check: adapter plugged in? udev rule for the USB node installed?", file=sys.stderr)
        return 2

    if args.scan:
        print(f"scanning CAN ids 1..{args.scan_max} (model {args.model}) ...")
        hits = []
        for mid in range(1, args.scan_max + 1):
            if (mid - 1) in fixed:
                print(f"[-- ] id=0x{mid:02X} {axis_name(mid):>2} frozen, skipped")
                continue
            motor = ctrl.add_damiao_motor(mid, 0x10 + mid, args.model)
            try:
                motor.request_feedback()
                state = None
                for _ in range(20):
                    ctrl.poll_feedback_once()
                    state = motor.get_state()
                    if state is not None:
                        break
                    time.sleep(0.008)
                if state is None:
                    print(f"[.. ] id=0x{mid:02X} {axis_name(mid):>2} no reply")
                else:
                    hits.append(mid)
                    print(f"[hit] id=0x{mid:02X} {axis_name(mid):>2} pos={state.pos:+.5f} rad "
                          f"vel={state.vel:+.3f} tor={state.torq:+.3f} "
                          f"status={state.status_code} fault={state.fault_code}")
            finally:
                motor.close()
        ctrl.close()
        print(f"\n{hits.__len__()} motor(s) answered: "
              + (", ".join(f"0x{h:02X}" for h in hits) if hits else "none"))
        if not hits:
            print("nothing answered -> power, wiring, bitrate or model, not the id")
        return 0 if hits else 3

    gravity_model = None
    fill = [float(v) for v in args.fill.split(",")] if args.fill else [0.0] * 6
    if len(fill) != 6:
        print("--fill needs six comma-separated values", file=sys.stderr)
        return 1
    if args.gravity:
        from gravity_bridge import GravityModel
        try:
            gravity_model = GravityModel(args.gravity_lib) if args.gravity_lib \
                else GravityModel()
        except FileNotFoundError as exc:
            print(exc, file=sys.stderr)
            return 2
        print("gravity model: firmware sources compiled for this PC")

    if fixed:
        print("frozen axes: " + ", ".join(
            f"J{axis}=0x{axis + 1:02X} at {value:+.4f} rad"
            for axis, value in sorted(fixed.items())))
    targets = [t for t in targets if (t - 1) not in fixed]
    for axis, value in fixed.items():
        fill[axis] = value

    if not targets:
        print("all requested axes are frozen by --fixed; nothing to read", file=sys.stderr)
        ctrl.close()
        return 1

    motors = []
    for motor_id in targets:
        motor = ctrl.add_damiao_motor(motor_id, 0x10 + motor_id, args.model)
        motors.append((motor_id, motor))

    names = ", ".join(f"0x{mid:02X}({axis_name(mid)})" for mid, _ in motors)
    print(f"adapter={args.device} channel={args.channel} model={args.model} "
          f"ids=[{names}] mode={'query' if args.query else 'passive'}")
    if not args.query:
        print("passive: waiting for feedback already on the bus (no TX)")

    hinted_idle = False
    last_seq = {mid: None for mid, _ in motors}
    last_print = {mid: 0.0 for mid, _ in motors}
    last_query = {mid: 0.0 for mid, _ in motors}
    latest = {}          # motor_id -> last known encoder angle, for the full pose
    counts = {mid: 0 for mid, _ in motors}
    query_period = 1.0 / args.query_hz if args.query_hz > 0 else 0.0
    min_interval = 1.0 / args.rate if args.rate > 0 else 0.0
    t0 = time.monotonic()
    deadline = t0 + args.duration if args.duration > 0 else None

    try:
        while deadline is None or time.monotonic() < deadline:
            loop_now = time.monotonic()
            if args.query:
                for motor_id, motor in motors:
                    if query_period and loop_now - last_query[motor_id] < query_period:
                        continue
                    last_query[motor_id] = loop_now
                    try:
                        motor.request_feedback()
                    except CallError as exc:
                        print(f"request_feedback failed: {exc}", file=sys.stderr)
            try:
                ctrl.poll_feedback_once()
            except CallError as exc:
                print(f"poll failed: {exc}", file=sys.stderr)
                break

            now = loop_now
            for motor_id, motor in motors:
                snapshot = motor.get_state_snapshot()
                if snapshot is None:
                    continue
                state = snapshot.state
                if last_seq[motor_id] == snapshot.feedback_sequence:
                    continue
                last_seq[motor_id] = snapshot.feedback_sequence
                counts[motor_id] += 1
                if now - last_print[motor_id] < min_interval:
                    continue
                last_print[motor_id] = now
                latest[motor_id] = state.pos
                extra = ""
                tau_axis = None
                if gravity_model is not None:
                    # Full pose: live value for every axis seen so far,
                    # --fill only for the ones that never reported.
                    encoder = list(fill)
                    for mid, pos in latest.items():
                        encoder[mid - 1] = pos
                    tau = gravity_model(encoder)
                    tau_axis = tau[motor_id - 1]
                    extra = (f" | tau[{axis_name(motor_id)}]={tau_axis:+.4f} N.m "
                             f"all=[" + " ".join(f"{v:+.3f}" for v in tau) + "]")
                print(f"[{now - t0:7.3f}s] id=0x{motor_id:02X} {axis_name(motor_id):>2} "
                      f"pos={state.pos:+.5f} rad ({state.pos * RAD2DEG:+.2f} deg) "
                      f"vel={state.vel:+7.3f} rad/s tor={state.torq:+6.3f} N.m "
                      f"T={state.t_mos:.0f}/{state.t_rotor:.0f}C "
                      f"status={state.status_code} fault={state.fault_code} "
                      f"age={snapshot.feedback_age_s * 1000:.0f}ms" + extra, flush=True)
                if writer:
                    writer.writerow([
                        f"{now - t0:.6f}", f"0x{motor_id:02X}", f"{state.pos:.6f}",
                        f"{state.vel:.6f}",
                        f"{state.torq:.6f}", f"{state.t_mos:.1f}", f"{state.t_rotor:.1f}",
                        state.status_code, state.fault_code,
                        f"{snapshot.feedback_age_s:.6f}",
                    ] + ([f"{tau_axis:.6f}"] if tau_axis is not None else []))
            if (not hinted_idle and not args.query and now - t0 > 3.0
                    and not any(counts.values())):
                hinted_idle = True
                print("still no feedback after 3s: the bus is probably idle "
                      "(nothing commanding the motors).", file=sys.stderr)
                print("if this is a bench test with only the adapter and one motor, "
                      "rerun with --query", file=sys.stderr)
            time.sleep(0.005)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            ctrl.close()
        except Exception:
            pass
        if csv_handle is not None:
            csv_handle.close()

    print("\n--- summary ---")
    for motor_id, _ in motors:
        print(f"  id=0x{motor_id:02X} {counts[motor_id]} updates")
    if not any(counts.values()):
        print("no feedback received.")
        if not args.query:
            print("  nothing on the bus: run the CtrBoard, or try --query")
        else:
            print("  query sent but no answer: wrong CAN bitrate/ID, motors unpowered, "
                  "or CANH/CANL swapped")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
