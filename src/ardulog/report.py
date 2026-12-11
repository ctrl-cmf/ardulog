"""Turn a summary into text, JSON or CSV."""

import csv

from . import __version__
from .summary import DIP_WINDOW

RAMP = " .:-=+*#"
PROFILE_WIDTH = 60


def fmt_time(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def profile(depth, width=PROFILE_WIDTH):
    """One line of text showing depth over time: a darker character is deeper.

    Returns (line, seconds per column). Each column is the mean of the samples
    that fall into it, and columns with no samples are left blank.
    """
    t0, t1 = depth[0][0], depth[-1][0]
    span = t1 - t0
    top = max(d for _, d in depth)
    sums = [0.0] * width
    counts = [0] * width
    for t, d in depth:
        i = min(width - 1, int((t - t0) / span * width)) if span > 0 else 0
        sums[i] += d
        counts[i] += 1
    chars = []
    for total, n in zip(sums, counts):
        if n == 0:
            chars.append(" ")
            continue
        level = max(0.0, total / n) / top if top > 0 else 0.0
        chars.append(RAMP[min(len(RAMP) - 1, round(level * (len(RAMP) - 1)))])
    return "".join(chars), span / width


def text(path, s, threshold):
    out = [f"ardulog {__version__}: {path}", ""]
    out.append(f"duration       {fmt_time(s.duration)}")
    if s.armed_time is not None:
        out.append(f"armed          {fmt_time(s.armed_time)}")
    out.append("")

    if s.max_depth is None:
        out.append("depth          no VFR_HUD or GLOBAL_POSITION_INT messages")
    else:
        out.append(f"depth source   {s.depth_source.upper()}")
        out.append(f"max depth      {s.max_depth:.2f} m at {fmt_time(s.max_depth_t)}")
        n = len(s.dives)
        word = "dive" if n == 1 else "dives"
        out.append(f"dive time      {fmt_time(s.dive_time)}  ({n} {word} deeper than {threshold:g} m)")
        for i, d in enumerate(s.dives, 1):
            out.append(
                f"  #{i:<2} {fmt_time(d.start)} - {fmt_time(d.end)}"
                f"  ({fmt_time(d.duration)})  max {d.max_depth:.2f} m"
            )
    out.append("")

    b = s.battery
    if b is None:
        out.append("battery        no SYS_STATUS data")
    else:
        out.append(f"battery        {b.samples} samples")
        if b.start_voltage is not None:
            out.append(f"  start        {b.start_voltage:.2f} V")
            out.append(f"  lowest       {b.min_voltage:.2f} V at {fmt_time(b.min_voltage_t)}")
            out.append(f"  end          {b.end_voltage:.2f} V")
            out.append(f"  drop         {b.drop:.2f} V from start to lowest")
            amps = "" if b.dip_current is None else f", {b.dip_current:.1f} A"
            out.append(f"  worst sag    {b.dip:.2f} V at {fmt_time(b.dip_t)}{amps} (vs the previous {DIP_WINDOW:.0f} s)")
        if b.peak_current is not None:
            out.append(f"  peak current {b.peak_current:.1f} A at {fmt_time(b.peak_current_t)}")
        if b.min_remaining is not None:
            out.append(f"  lowest left  {b.min_remaining} %")
    out.append("")

    if s.events:
        out.append(f"events         {len(s.events)}")
        for e in s.events:
            repeat = f" (x{e.count})" if e.count > 1 else ""
            out.append(f"  {fmt_time(e.t)}  {e.kind:<9} {e.text}{repeat}")
    else:
        out.append("events         none")
    return "\n".join(out)


def profile_text(depth):
    line, step = profile(depth)
    top = max(d for _, d in depth)
    return f"depth profile (0 to {top:.1f} m, one column is {step:.0f} s)\n  |{line}|"


def as_dict(path, s, threshold):
    b = s.battery
    return {
        "file": path,
        "duration_s": s.duration,
        "armed_s": s.armed_time,
        "depth_source": s.depth_source,
        "max_depth_m": s.max_depth,
        "max_depth_t_s": s.max_depth_t,
        "dive_threshold_m": threshold,
        "dive_time_s": s.dive_time,
        "dives": [
            {
                "start_s": d.start,
                "end_s": d.end,
                "duration_s": d.duration,
                "max_depth_m": d.max_depth,
                "max_depth_t_s": d.max_depth_t,
            }
            for d in s.dives
        ],
        "battery": None
        if b is None
        else {
            "samples": b.samples,
            "start_v": b.start_voltage,
            "min_v": b.min_voltage,
            "min_v_t_s": b.min_voltage_t,
            "end_v": b.end_voltage,
            "drop_v": b.drop,
            "worst_sag_v": b.dip,
            "worst_sag_t_s": b.dip_t,
            "worst_sag_current_a": b.dip_current,
            "peak_current_a": b.peak_current,
            "peak_current_t_s": b.peak_current_t,
            "min_remaining_pct": b.min_remaining,
        },
        "events": [
            {"t_s": e.t, "kind": e.kind, "text": e.text, "count": e.count} for e in s.events
        ],
    }


def write_csv(path, log):
    """Depth and battery samples, one row per sample, in time order."""
    rows = [(t, d, None, None, None) for t, d in log.depth]
    rows += [(b.t, None, b.voltage, b.current, b.remaining) for b in log.battery]
    rows.sort(key=lambda r: r[0])
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "unix_time", "depth_m", "voltage_v", "current_a", "remaining_pct"])
        for t, depth, volts, amps, pct in rows:
            w.writerow(
                [f"{t:.3f}", f"{log.start + t:.3f}"]
                + ["" if v is None else v for v in (depth, volts, amps, pct)]
            )
