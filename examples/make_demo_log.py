"""Write a synthetic dive to demo.tlog, to try ardulog without a real vehicle.

    python examples/make_demo_log.py && ardulog demo.tlog
"""

import math
import os
import sys

from pymavlink.dialects.v20 import ardupilotmega as mav

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))
from synth import EKF_OK, TlogWriter  # noqa: E402

with TlogWriter("demo.tlog") as w:
    for t in range(0, 601, 2):
        under = 60 <= t <= 480
        depth = 8 * math.sin(math.pi * (t - 60) / 420) if under else 0
        loaded = 200 < t < 240  # thrusters at full power for 40 s
        w.heartbeat(t, armed=30 <= t <= 520)
        w.vfr_hud(t, depth)
        w.sys_status(
            t,
            volts=16.2 - 0.003 * t - (0.6 if loaded else 0),
            amps=15 if loaded else 3,
            percent=100 - t // 12,
        )
    w.ekf(0, EKF_OK)
    w.ekf(300, mav.EKF_ATTITUDE)
    w.ekf(310, EKF_OK)
    w.statustext(250, "Leak detected", mav.MAV_SEVERITY_CRITICAL)
    w.statustext(251, "Leak detected", mav.MAV_SEVERITY_CRITICAL)
