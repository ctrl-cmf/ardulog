import pytest

from ardulog import parse
from ardulog.parse import BatterySample, Log
from ardulog.summary import battery_stats, find_dives, summarise, worst_dip
from synth import TlogWriter


def series(values, step=1.0):
    return [(i * step, v) for i, v in enumerate(values)]


def test_single_dive():
    depth = series([0, 0.1, 1, 3, 5, 3, 1, 0.1, 0])
    (dive,) = find_dives(depth)
    assert dive.start == 2
    assert dive.end == 7  # first sample shallower than 0.25 m
    assert dive.duration == 5
    assert (dive.max_depth, dive.max_depth_t) == (5, 4)


def test_two_dives():
    depth = series([0, 2, 2, 0, 0, 4, 0])
    first, second = find_dives(depth)
    assert (first.start, first.end) == (1, 3)
    assert (second.start, second.end) == (5, 6)
    assert second.max_depth == 4


def test_wave_bobbing_at_the_surface_is_one_dive():
    # Hovers around the 0.5 m threshold but never gets shallower than 0.25 m.
    depth = series([0, 0.6, 0.4, 0.6, 0.3, 0.7, 2, 0])
    assert len(find_dives(depth)) == 1


def test_log_that_ends_underwater():
    (dive,) = find_dives(series([0, 1, 2, 3]))
    assert (dive.start, dive.end) == (1, 3)


def test_no_dive_when_never_deep_enough():
    assert find_dives(series([0, 0.2, 0.4, 0.1])) == []


def test_custom_threshold():
    assert len(find_dives(series([0, 0.2, 0.4, 0.1]), threshold=0.3)) == 1
    with pytest.raises(ValueError):
        find_dives([], threshold=0)


def test_battery_sag():
    samples = [
        BatterySample(0, 16.0, 1.0, 100),
        BatterySample(2, 16.2, 1.0, 100),
        BatterySample(4, 15.8, 1.0, 99),
        BatterySample(30, 14.9, 18.0, 90),
        BatterySample(31, 15.5, 4.0, 90),
        BatterySample(60, 15.3, 3.0, 85),
    ]
    stats = battery_stats(samples)
    assert stats.start_voltage == pytest.approx(16.0)  # median of the first 10 s
    assert stats.min_voltage == pytest.approx(14.9)
    assert stats.min_voltage_t == 30
    assert stats.end_voltage == pytest.approx(15.3)
    assert stats.drop == pytest.approx(1.1)
    # 14.9 V at 30 s against 16.2 V at 2 s
    assert stats.dip == pytest.approx(1.3)
    assert (stats.dip_t, stats.dip_current) == (30, 18.0)
    assert (stats.peak_current, stats.peak_current_t) == (18.0, 30)
    assert stats.min_remaining == 85


def test_dip_ignores_slow_discharge_and_sees_load_sag():
    # 0.01 V per second of steady discharge, plus a 1 V sag at 100 s that recovers.
    samples = [BatterySample(t, 16.0 - 0.01 * t, None, None) for t in range(0, 200, 5)]
    base = next(s for s in samples if s.t == 100)
    base.voltage -= 1.0
    dip, sample = worst_dip(samples)
    assert sample.t == 100
    assert dip == pytest.approx(1.0 + 0.01 * 30, abs=0.06)  # 0.3 V fell before it too


def test_battery_without_current_or_voltage():
    stats = battery_stats([BatterySample(0, None, None, 70), BatterySample(1, None, None, 60)])
    assert stats.drop is None and stats.dip is None
    assert stats.peak_current is None
    assert stats.min_remaining == 60


def test_sag_is_never_negative():
    stats = battery_stats([BatterySample(0, 15.0, None, None), BatterySample(5, 15.0, None, None)])
    assert stats.drop == 0 and stats.dip == 0


def test_summarise_end_to_end(tmp_path):
    path = tmp_path / "dive.tlog"
    depths = [0, 0, 1, 2, 4, 6, 6, 3, 1, 0, 0]
    volts = [16.0, 16.0, 16.0, 15.5, 15.2, 15.0, 15.0, 15.3, 15.5, 15.6, 15.6]
    with TlogWriter(path) as w:
        for i, (d, v) in enumerate(zip(depths, volts)):
            t = 5 * i  # one sample every 5 s
            w.heartbeat(t, armed=1 <= i <= 9)
            w.vfr_hud(t, d)
            w.sys_status(t, volts=v, amps=2.0, percent=100 - i)
    s = summarise(parse.read(str(path)))
    assert s.duration == pytest.approx(50)
    assert s.max_depth == pytest.approx(6)
    assert s.max_depth_t == pytest.approx(25)
    assert s.dive_time == pytest.approx(35)  # sample 2 until sample 9
    assert s.armed_time == pytest.approx(45)
    assert s.battery.start_voltage == pytest.approx(16.0)
    assert s.battery.drop == pytest.approx(1.0)
    assert s.battery.dip == pytest.approx(1.0)  # 16.0 V down to 15.0 V within 30 s


def test_summarise_log_without_depth_or_battery():
    log = Log(path="x", start=0, duration=5, n_messages=1, depth_source=None)
    s = summarise(log)
    assert s.max_depth is None and s.dives == [] and s.dive_time == 0
    assert s.battery is None
