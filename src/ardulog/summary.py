"""Numbers worked out from a parsed log."""

import statistics
from collections import deque
from dataclasses import dataclass, field

# Battery voltage at the start is the median of the first few seconds of samples.
START_WINDOW = 10.0

# A dip is measured against the highest voltage in this many seconds before it.
DIP_WINDOW = 30.0


@dataclass
class Dive:
    start: float
    end: float
    max_depth: float
    max_depth_t: float

    @property
    def duration(self):
        return self.end - self.start


@dataclass
class BatteryStats:
    samples: int
    start_voltage: float | None = None
    min_voltage: float | None = None
    min_voltage_t: float | None = None
    end_voltage: float | None = None
    dip: float | None = None
    dip_t: float | None = None
    dip_current: float | None = None
    peak_current: float | None = None
    peak_current_t: float | None = None
    min_remaining: int | None = None

    @property
    def drop(self):
        """Start voltage minus the lowest voltage seen (includes discharge)."""
        if self.start_voltage is None or self.min_voltage is None:
            return None
        return max(0.0, self.start_voltage - self.min_voltage)


@dataclass
class Summary:
    duration: float
    armed_time: float | None
    depth_source: str | None
    max_depth: float | None
    max_depth_t: float | None
    dives: list = field(default_factory=list)
    battery: BatteryStats | None = None
    events: list = field(default_factory=list)

    @property
    def dive_time(self):
        return sum(d.duration for d in self.dives)


def find_dives(depth, threshold=0.5):
    """Split a depth series into dives.

    A dive starts at the first sample at or below `threshold` metres of depth
    and ends at the first sample shallower than half of it. The gap between the
    two stops waves at the surface from splitting one dive into many. If the
    log ends while still submerged, the dive ends at the last sample.
    """
    if threshold <= 0:
        raise ValueError("threshold must be positive")
    leave = threshold / 2
    dives = []
    cur = None
    for t, d in depth:
        if cur is None:
            if d >= threshold:
                cur = Dive(t, t, d, t)
        elif d < leave:
            cur.end = t
            dives.append(cur)
            cur = None
        else:
            cur.end = t
            if d > cur.max_depth:
                cur.max_depth, cur.max_depth_t = d, t
    if cur is not None:
        dives.append(cur)
    return dives


def worst_dip(samples):
    """Largest fall of a voltage below the highest one in the previous DIP_WINDOW.

    This picks out sag under load (it recovers when the load goes away) and
    mostly ignores the slow fall from discharge. Returns (dip, sample) or None.
    """
    window = deque()  # samples with falling voltage, so window[0] is the highest
    best = None
    for s in samples:
        if s.voltage is None:
            continue
        while window and window[0].t < s.t - DIP_WINDOW:
            window.popleft()
        while window and window[-1].voltage <= s.voltage:
            window.pop()
        window.append(s)
        dip = window[0].voltage - s.voltage
        if best is None or dip > best[0]:
            best = (dip, s)
    return best


def battery_stats(samples):
    volts = [(s.t, s.voltage) for s in samples if s.voltage is not None]
    amps = [(s.t, s.current) for s in samples if s.current is not None]
    left = [s.remaining for s in samples if s.remaining is not None]
    stats = BatteryStats(samples=len(samples))
    if volts:
        t0 = volts[0][0]
        early = [v for t, v in volts if t - t0 <= START_WINDOW]
        stats.start_voltage = statistics.median(early)
        stats.min_voltage_t, stats.min_voltage = min(volts, key=lambda p: p[1])
        stats.end_voltage = volts[-1][1]
        stats.dip, sample = worst_dip(samples)
        stats.dip_t, stats.dip_current = sample.t, sample.current
    if amps:
        stats.peak_current_t, stats.peak_current = max(amps, key=lambda p: p[1])
    if left:
        stats.min_remaining = min(left)
    return stats


def summarise(log, dive_threshold=0.5):
    out = Summary(
        duration=log.duration,
        armed_time=log.armed_time,
        depth_source=log.depth_source,
        max_depth=None,
        max_depth_t=None,
        events=log.events,
    )
    if log.depth:
        out.max_depth_t, out.max_depth = max(log.depth, key=lambda p: p[1])
        out.dives = find_dives(log.depth, dive_threshold)
    if log.battery:
        out.battery = battery_stats(log.battery)
    return out
