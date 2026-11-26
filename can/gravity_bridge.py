#!/usr/bin/env python3
"""ctypes bridge to the firmware's own gravity compensation.

The shared library is built from the CtrBoard sources without modification:

    3-20-new-controller-arm/User/gravity/gravity_comp.c
    3-20-new-controller-arm/User/gravity/gravity_math.c
    3-20-new-controller-arm/User/gravity/gravity_identified.c

so whatever DH table, link masses or identified correction the firmware uses
today is exactly what the PC evaluates. Rebuild with:

    cmake -S gravity -B gravity/build && cmake --build gravity/build

Two libraries are produced:
    libgravity.so      same configuration as the firmware (identified on)
    libgravity_cad.so  GRAVITY_IDENTIFIED_ENABLE=0, for reference comparison
"""

from __future__ import annotations

import ctypes
from pathlib import Path

DEFAULT_LIB = Path(__file__).resolve().parents[1] / "gravity" / "build" / "libgravity.so"
CAD_LIB = Path(__file__).resolve().parents[1] / "gravity" / "build" / "libgravity_cad.so"


class GravityModel:
    """Calls GravityComp_Calculate(encoder[6], torque[6])."""

    def __init__(self, lib_path: Path | str = DEFAULT_LIB):
        path = Path(lib_path)
        if not path.exists():
            raise FileNotFoundError(
                f"{path} not found; build it with:\n"
                f"  cmake -S gravity -B gravity/build && "
                f"cmake --build gravity/build"
            )
        self.lib = ctypes.CDLL(str(path))
        self.lib.GravityComp_Calculate.restype = None
        self.lib.GravityComp_Calculate.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        ]
        self.lib.GravityComp_EncoderToModelQ.restype = None
        self.lib.GravityComp_EncoderToModelQ.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        ]
        self._array = ctypes.c_float * 6

    def __call__(self, encoder_angles) -> list[float]:
        if len(encoder_angles) != 6:
            raise ValueError("expected six encoder angles")
        enc = self._array(*[float(v) for v in encoder_angles])
        out = self._array()
        self.lib.GravityComp_Calculate(enc, out)
        return list(out)

    def model_q(self, encoder_angles) -> list[float]:
        """Encoder angles -> unified model angles (q = sign*(enc-zero)+offset)."""
        if len(encoder_angles) != 6:
            raise ValueError("expected six encoder angles")
        enc = self._array(*[float(v) for v in encoder_angles])
        out = self._array()
        self.lib.GravityComp_EncoderToModelQ(enc, out)
        return list(out)
