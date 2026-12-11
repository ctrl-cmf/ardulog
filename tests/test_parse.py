import pytest
from pymavlink.dialects.v20 import ardupilotmega as mav

from ardulog import parse
from synth import EKF_OK, TlogWriter


def test_depth_from_vfr_hud(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        for i in range(5):
            w.vfr_hud(i, depth=i * 0.5)
    log = parse.read(str(path))
    assert log.depth_source == "vfr_hud"
    assert [t for t, _ in log.depth] == pytest.approx(range(5))
    assert [d for _, d in log.depth] == pytest.approx([i * 0.5 for i in range(5)])
    assert log.duration == pytest.approx(4)
    assert log.n_messages == 5


def test_depth_falls_back_to_global_position(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.global_position(0, 1.25)
        w.global_position(1, 2.5)
    log = parse.read(str(path))
    assert log.depth_source == "global_position_int"
    assert [d for _, d in log.depth] == pytest.approx([1.25, 2.5])


def test_depth_source_can_be_forced(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.vfr_hud(0, 1.0)
        w.global_position(0, 3.0)
    assert parse.read(str(path), "vfr_hud").depth[0][1] == pytest.approx(1.0)
    assert parse.read(str(path), "global_position_int").depth[0][1] == pytest.approx(3.0)
    with pytest.raises(ValueError):
        parse.read(str(path), "baro")


def test_battery_ignores_invalid_fields(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.sys_status(0, volts=15.8, amps=2.5, percent=90)
        w.sys_status(1, volts=None, amps=None, percent=None)
        w.sys_status(2, volts=15.1, amps=None, percent=80)
    log = parse.read(str(path))
    assert len(log.battery) == 2
    first, second = log.battery
    assert (first.voltage, first.current, first.remaining) == (15.8, 2.5, 90)
    assert (second.voltage, second.current, second.remaining) == (15.1, None, 80)


def test_statustext_classification(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.statustext(1, "Leak detected", mav.MAV_SEVERITY_CRITICAL)
        w.statustext(2, "Lost manual control", mav.MAV_SEVERITY_CRITICAL)
        w.statustext(3, "EKF variance", mav.MAV_SEVERITY_WARNING)
        w.statustext(4, "Motor 3 failed", mav.MAV_SEVERITY_ERROR)
        w.statustext(5, "Arming motors", mav.MAV_SEVERITY_INFO)
    kinds = [(e.kind, e.text) for e in parse.read(str(path)).events]
    assert kinds == [
        ("leak", "Leak detected"),
        ("failsafe", "Lost manual control"),
        ("ekf", "EKF variance"),
        ("error", "Motor 3 failed"),
    ]


def test_repeated_messages_are_merged(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.heartbeat(0)  # times are relative to the first message
        for t in (10, 11, 12, 13):
            w.statustext(t, "Leak detected", mav.MAV_SEVERITY_CRITICAL)
        w.statustext(60, "Leak detected", mav.MAV_SEVERITY_CRITICAL)
    events = parse.read(str(path)).events
    assert [(e.t, e.count) for e in events] == [(10, 4), (60, 1)]


def test_ekf_lost_and_regained(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.ekf(0, EKF_OK)
        w.ekf(1, EKF_OK)
        w.ekf(2, EKF_OK & ~mav.EKF_VELOCITY_HORIZ)
        w.ekf(3, EKF_OK & ~mav.EKF_VELOCITY_HORIZ)
        w.ekf(4, EKF_OK)
    events = parse.read(str(path)).events
    assert [(e.t, e.text) for e in events] == [
        (2, "EKF horizontal velocity lost"),
        (4, "EKF horizontal velocity regained"),
    ]


def test_ekf_flag_never_set_is_not_an_event(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.ekf(0, mav.EKF_ATTITUDE)
        w.ekf(1, mav.EKF_ATTITUDE | mav.EKF_VELOCITY_HORIZ)
        w.ekf(2, mav.EKF_ATTITUDE)
    events = parse.read(str(path)).events
    assert [e.text for e in events] == ["EKF horizontal velocity lost"]


def test_heartbeat_armed_time_and_critical_status(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.heartbeat(0)
        w.heartbeat(1, gcs=True)
        w.heartbeat(5, armed=True)
        w.heartbeat(15, armed=True, status=mav.MAV_STATE_CRITICAL)
        w.heartbeat(16, armed=True, status=mav.MAV_STATE_CRITICAL)
        w.heartbeat(25, armed=False)
        w.heartbeat(30)
    log = parse.read(str(path))
    assert log.armed_time == pytest.approx(20)
    assert [(e.t, e.kind, e.text) for e in log.events] == [
        (15, "failsafe", "system status CRITICAL")
    ]


def test_no_heartbeat_means_unknown_armed_time(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.vfr_hud(0, 1)
    assert parse.read(str(path)).armed_time is None


def test_missing_and_empty_files(tmp_path):
    with pytest.raises(parse.LogError, match="no such file"):
        parse.read(str(tmp_path / "nope.tlog"))
    empty = tmp_path / "empty.tlog"
    empty.write_bytes(b"")
    with pytest.raises(parse.LogError, match="no MAVLink messages"):
        parse.read(str(empty))
    junk = tmp_path / "junk.tlog"
    junk.write_text("this is not a log\n" * 20)
    with pytest.raises(parse.LogError, match="no MAVLink messages"):
        parse.read(str(junk))


def test_events_come_out_in_time_order(tmp_path):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.statustext(0, "Leak detected", mav.MAV_SEVERITY_CRITICAL)
        w.ekf(1, EKF_OK)
        w.ekf(20, mav.EKF_ATTITUDE)
        w.statustext(10, "Lost manual control", mav.MAV_SEVERITY_CRITICAL)
    assert [e.t for e in parse.read(str(path)).events] == [0, 10, 20, 20]
