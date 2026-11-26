#!/usr/bin/env python3
"""Compute gravity compensation for all six axes of an arbitrary pose.

The model is the firmware's own compiled code (see gravity/README.md), so the
numbers here are what the CtrBoard would compute for the same encoder angles.

Examples:
    python3 gravity/calc.py --q "0,-1.54,-1.66,1.52,0,0"     # six axes, table
    python3 gravity/calc.py --zero                            # joint-map zero pose
    python3 gravity/calc.py --q-file poses.txt                # one pose per line
    echo "0 -1.54 -1.66 1.52 0 0" | python3 gravity/calc.py   # stdin
    python3 gravity/calc.py --q "..." --cad                   # CAD model only
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "can"))

from gravity_bridge import CAD_LIB, DEFAULT_LIB, GravityModel  # noqa: E402

# GRAVITY_JOINT_MAP encoder_zero from gravity_config.h
ENCODER_ZERO = [0.0, -1.54, -1.66, 1.52, 0.0, 0.0]
# URDF / models 目录里的命名是 J0..J5，和 CAN ID 1..6 一一对应。
# （固件 gravity_config.h 的注释把同一批轴叫 J1..J6，注意差一位。）
AXES = [f"J{i}" for i in range(6)]
CAN_IDS = [f"0x{i + 1:02X}" for i in range(6)]


def parse_pose(text: str) -> list[float]:
    values = [float(v) for v in text.replace(",", " ").split()]
    if len(values) != 6:
        raise ValueError(f"expected six angles, got {len(values)}: {text!r}")
    return values


def read_poses(args) -> list[list[float]]:
    if args.q is not None:
        return [parse_pose(args.q)]
    if args.zero:
        return [ENCODER_ZERO]
    lines = Path(args.q_file).read_text(encoding="utf-8").splitlines() if args.q_file \
        else sys.stdin.read().splitlines()
    poses = []
    for line in lines:
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        poses.append(parse_pose(line))
    return poses


def print_table(pose: list[float], q: list[float], tau: list[float], model_name: str) -> None:
    print(f"model: {model_name}")
    print("axis  CAN ID   encoder(rad)   model q(rad)    tau(N.m)")
    print("      ------   -------------- ------------- -------------")
    for i in range(6):
        print(f"{AXES[i]:<5} {CAN_IDS[i]:<7}  {pose[i]:+13.5f} {q[i]:+13.5f} {tau[i]:+13.4f}")
    print(f"               {'':<13} {'sum |tau|':>13} {sum(abs(v) for v in tau):13.4f}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Six-axis gravity compensation for a given pose.")
    p.add_argument("--q", default=None, help='six encoder angles, e.g. "0,-1.54,-1.66,1.52,0,0"')
    p.add_argument("--zero", action="store_true", help="use the joint-map zero pose")
    p.add_argument("--q-file", default=None, help="file with one pose per line")
    p.add_argument("--cad", action="store_true", help="use the CAD-only model (identified off)")
    p.add_argument("--csv", type=Path, default=None, help="write results to CSV")
    args = p.parse_args(argv)

    poses = read_poses(args)
    if not poses:
        print("no pose given; use --q, --zero, --q-file or pipe lines on stdin",
              file=sys.stderr)
        return 1

    model = GravityModel(CAD_LIB if args.cad else DEFAULT_LIB)
    model_name = "CAD only (identified correction off)" if args.cad \
        else "firmware configuration (identified correction on)"

    writer = None
    if args.csv is not None:
        handle = args.csv.open("w", newline="")
        writer = csv.writer(handle)
        writer.writerow(["pose", "enc0", "enc1", "enc2", "enc3", "enc4", "enc5",
                         "q0", "q1", "q2", "q3", "q4", "q5",
                         "tau0", "tau1", "tau2", "tau3", "tau4", "tau5"])

    results = []
    for index, pose in enumerate(poses):
        q = model.model_q(pose)
        tau = model(pose)
        results.append((pose, q, tau))
        if writer is not None:
            writer.writerow([index] + [f"{v:.6f}" for v in pose + q + tau])

    if args.csv is not None:
        handle.close()
        print(f"wrote {len(results)} pose(s) to {args.csv}")

    if len(results) == 1:
        pose, q, tau = results[0]
        print_table(pose, q, tau, model_name)
        print()
        print("copy-paste:  echo "
              + ",".join(f"{v:.5f}" for v in pose) + " | gravity-cli")
    else:
        print(f"{'pose':>5}  " + "  ".join(f"{a:>9}" for a in AXES)
              + "     (J0..J5 = CAN 0x01..0x06)")
        for index, (_pose, _q, tau) in enumerate(results):
            print(f"{index:>5}  " + "  ".join(f"{v:+9.4f}" for v in tau))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
