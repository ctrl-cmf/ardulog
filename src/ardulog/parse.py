"""Read a tlog with pymavlink and pull out the series and events we care about."""

import math
import os
from dataclasses import dataclass, field

from pymavlink import mavutil
from pymavlink.dialects.v20 import ardupilotmega as mav

DEPTH_SOURCES = ("auto", "vfr_hud", "global_position_int")

# ArduSub repeats some messages every second while a condition holds, so
# events of the same kind and text closer together than this (seconds) are merged.
MERGE_WINDOW = 10.0

FAILSAFE_WORDS = ("failsafe", "lost manual control", "low battery", "crash")

EKF_FLAGS = (
    ("attitude", mav.EKF_ATTITUDE),
    ("horizontal velocity", mav.EKF_VELOCITY_HORIZ),
    ("vertical velocity", mav.EKF_VELOCITY_VERT),
    ("relative horizontal position", mav.EKF_POS_HORIZ_REL),
    ("absolute horizontal position", mav.EKF_POS_HORIZ_ABS),
    ("absolute vertical position", mav.EKF_POS_VERT_ABS),
)

GCS_SYSTEM_ID = 255
UINT16_MAX = 65535


class LogError(Exception):
    pass


@dataclass
class Event:
    t: float  # seconds since the first message in the log
    kind: str  # "leak", "failsafe", "ekf" or "error"
    text: str
    count: int = 1
    last: float = field(default=0.0, repr=False)  # time of the latest repeat


@dataclass
class BatterySample:
    t: float
    voltage: float | None  # volts
    current: float | None  # amps
    remaining: int | None  # percent


@dataclass
class Log:
    path: str
    start: float  # unix time of the first message
    duration: float
    n_messages: int
    depth_source: str | None
    depth: list[tuple[float, float]] = field(default_factory=list)  # (t, metres)
    battery: list[BatterySample] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    armed_time: float | None = None


def classify_text(text, severity):
    """Map a STATUSTEXT to an event kind, or None if it is not interesting."""
    low = text.lower()
    if "leak" in low:
        return "leak"
    if "ekf" in low:
        return "ekf"
    if any(word in low for word in FAILSAFE_WORDS):
        return "failsafe"
    if severity <= mav.MAV_SEVERITY_ERROR:
        return "error"
    return None


class _Events:
    """Collects events and merges repeats of the same message."""

    def __init__(self):
        self.items = []
        self._last = {}

    def add(self, t, kind, text):
        prev = self._last.get((kind, text))
        if prev is not None and t - prev.last <= MERGE_WINDOW:
            prev.count += 1
            prev.last = t
            return
        event = Event(t, kind, text, last=t)
        self._last[(kind, text)] = event
        self.items.append(event)


class _Ekf:
    """Turns EKF_STATUS_REPORT flags into lost/regained events."""

    def __init__(self, events):
        self.events = events
        self.state = {}
        self.lost = set()

    def update(self, t, flags):
        for name, bit in EKF_FLAGS:
            now = bool(flags & bit)
            before = self.state.get(name)
            self.state[name] = now
            if before and not now:
                self.lost.add(name)
                self.events.add(t, "ekf", f"EKF {name} lost")
            elif now and before is False and name in self.lost:
                self.lost.discard(name)
                self.events.add(t, "ekf", f"EKF {name} regained")


def read(path, depth_source="auto"):
    if depth_source not in DEPTH_SOURCES:
        raise ValueError(f"depth_source must be one of {', '.join(DEPTH_SOURCES)}")
    if not os.path.isfile(path):
        raise LogError(f"cannot open {path}: no such file")
    try:
        conn = mavutil.mavlink_connection(path, dialect="ardupilotmega")
    except OSError as exc:
        raise LogError(f"cannot open {path}: {exc.strerror or exc}") from exc

    first = last = None
    n = 0
    hud, glob, battery = [], [], []
    events = _Events()
    ekf = _Ekf(events)
    armed_time = 0.0
    saw_heartbeat = False
    prev_beat = None  # (t, armed)
    prev_status = None

    try:
        while True:
            msg = conn.recv_match()
            if msg is None:
                break
            kind = msg.get_type()
            if kind == "BAD_DATA":
                continue
            ts = msg._timestamp
            if first is None:
                first = last = ts
            first, last = min(first, ts), max(last, ts)
            n += 1
            t = ts - first
            if msg.get_srcSystem() == GCS_SYSTEM_ID:
                continue

            if kind == "VFR_HUD":
                if math.isfinite(msg.alt):
                    hud.append((t, 0.0 - msg.alt))
            elif kind == "GLOBAL_POSITION_INT":
                glob.append((t, 0.0 - msg.relative_alt / 1000.0))
            elif kind == "SYS_STATUS":
                volts = None if msg.voltage_battery == UINT16_MAX else msg.voltage_battery / 1000
                amps = None if msg.current_battery < 0 else msg.current_battery / 100
                pct = None if msg.battery_remaining < 0 else msg.battery_remaining
                if volts is not None or amps is not None or pct is not None:
                    battery.append(BatterySample(t, volts, amps, pct))
            elif kind == "STATUSTEXT":
                text = msg.text.strip()
                what = classify_text(text, msg.severity)
                if what and text:
                    events.add(t, what, text)
            elif kind == "EKF_STATUS_REPORT":
                ekf.update(t, msg.flags)
            elif kind == "HEARTBEAT":
                if msg.type == mav.MAV_TYPE_GCS or msg.autopilot == mav.MAV_AUTOPILOT_INVALID:
                    continue
                armed = bool(msg.base_mode & mav.MAV_MODE_FLAG_SAFETY_ARMED)
                if prev_beat is not None and prev_beat[1]:
                    armed_time += t - prev_beat[0]
                prev_beat = (t, armed)
                saw_heartbeat = True
                critical = (mav.MAV_STATE_CRITICAL, mav.MAV_STATE_EMERGENCY)
                if msg.system_status in critical and prev_status not in critical:
                    name = "CRITICAL" if msg.system_status == mav.MAV_STATE_CRITICAL else "EMERGENCY"
                    events.add(t, "failsafe", f"system status {name}")
                prev_status = msg.system_status
    except OSError as exc:
        raise LogError(f"error reading {path}: {exc}") from exc
    finally:
        conn.close()

    if n == 0:
        raise LogError(f"no MAVLink messages found in {path}")

    if depth_source == "auto":
        depth_source = "vfr_hud" if hud else ("global_position_int" if glob else None)
    rows = {"vfr_hud": hud, "global_position_int": glob}.get(depth_source, [])

    return Log(
        path=path,
        start=first,
        duration=last - first,
        n_messages=n,
        depth_source=depth_source if rows else None,
        depth=rows,
        battery=battery,
        events=sorted(events.items, key=lambda e: e.t),
        armed_time=armed_time if saw_heartbeat else None,
    )
