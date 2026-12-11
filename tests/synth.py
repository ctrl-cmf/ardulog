"""Write small synthetic tlog files with pymavlink.

A tlog is a MAVLink byte stream where every packet is preceded by an 8 byte
big-endian timestamp in microseconds.
"""

import struct

from pymavlink.dialects.v20 import ardupilotmega as mav

START = 1_800_000_000.0  # an arbitrary unix time, only differences matter


class TlogWriter:
    def __init__(self, path, system=1):
        self._f = open(path, "wb")
        self._mav = mav.MAVLink(None, srcSystem=system, srcComponent=1)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._f.close()

    def _write(self, t, msg, system=None):
        if system is not None:
            self._mav.srcSystem = system
        data = msg.pack(self._mav)
        self._f.write(struct.pack(">Q", round((START + t) * 1e6)) + data)

    def heartbeat(self, t, armed=False, status=mav.MAV_STATE_ACTIVE, gcs=False):
        mode = mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
        if armed:
            mode |= mav.MAV_MODE_FLAG_SAFETY_ARMED
        if gcs:
            msg = self._mav.heartbeat_encode(
                mav.MAV_TYPE_GCS, mav.MAV_AUTOPILOT_INVALID, 0, 0, mav.MAV_STATE_ACTIVE
            )
            self._write(t, msg, system=255)
            self._mav.srcSystem = 1
        else:
            msg = self._mav.heartbeat_encode(
                mav.MAV_TYPE_SUBMARINE, mav.MAV_AUTOPILOT_ARDUPILOTMEGA, mode, 0, status
            )
            self._write(t, msg)

    def vfr_hud(self, t, depth):
        self._write(t, self._mav.vfr_hud_encode(0, 0, 0, 0, -depth, 0))

    def global_position(self, t, depth):
        msg = self._mav.global_position_int_encode(0, 0, 0, 0, round(-depth * 1000), 0, 0, 0, 0)
        self._write(t, msg)

    def sys_status(self, t, volts=None, amps=None, percent=None):
        mv = 65535 if volts is None else round(volts * 1000)
        ca = -1 if amps is None else round(amps * 100)
        pct = -1 if percent is None else percent
        self._write(
            t, self._mav.sys_status_encode(0, 0, 0, 0, mv, ca, pct, 0, 0, 0, 0, 0, 0)
        )

    def statustext(self, t, text, severity=mav.MAV_SEVERITY_INFO):
        self._write(t, self._mav.statustext_encode(severity, text.encode()))

    def ekf(self, t, flags):
        self._write(t, self._mav.ekf_status_report_encode(flags, 0, 0, 0, 0, 0))


EKF_OK = mav.EKF_ATTITUDE | mav.EKF_VELOCITY_HORIZ | mav.EKF_VELOCITY_VERT
