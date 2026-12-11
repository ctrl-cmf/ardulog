import csv
import json

import pytest
from pymavlink.dialects.v20 import ardupilotmega as mav

from ardulog import parse
from ardulog.cli import main
from ardulog.report import RAMP, fmt_time, profile
from synth import EKF_OK, TlogWriter


@pytest.fixture
def dive_log(tmp_path):
    path = tmp_path / "dive.tlog"
    depths = [0, 0, 1, 3, 6, 6, 3, 1, 0, 0]
    with TlogWriter(path) as w:
        for t, d in enumerate(depths):
            w.heartbeat(t, armed=True)
            w.vfr_hud(t, d)
            w.sys_status(t, volts=16.0 - (0.5 if t == 5 else 0), amps=2.0, percent=95)
        w.ekf(2, EKF_OK)
        w.ekf(6, mav.EKF_ATTITUDE)
        w.statustext(5, "Leak detected", mav.MAV_SEVERITY_CRITICAL)
    return str(path)


def test_fmt_time():
    assert fmt_time(0) == "0:00:00"
    assert fmt_time(75.4) == "0:01:15"
    assert fmt_time(3725) == "1:02:05"


def test_profile_scales_to_max_depth():
    line, step = profile([(0, 0), (1, 5), (2, 10), (3, 5)], width=4)
    assert line[0] == " " and line[2] == "#"
    assert line[1] == line[3] and RAMP.index(line[0]) < RAMP.index(line[1]) < RAMP.index(line[2])
    assert step == pytest.approx(0.75)


def test_profile_blank_where_no_samples():
    line, _ = profile([(0, 2), (10, 2)], width=5)
    assert line == "#   #"


def test_text_output(dive_log, capsys):
    assert main([dive_log]) == 0
    out = capsys.readouterr().out
    assert "max depth      6.00 m at 0:00:04" in out
    assert "dive time      0:00:06  (1 dive deeper than 0.5 m)" in out
    assert "drop         0.50 V from start to lowest" in out
    assert "worst sag    0.50 V at 0:00:05, 2.0 A" in out
    assert "leak" in out and "Leak detected" in out
    assert "EKF horizontal velocity lost" in out
    assert "depth profile (0 to 6.0 m" in out


def test_json_output(dive_log, capsys):
    assert main([dive_log, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["max_depth_m"] == pytest.approx(6)
    assert data["depth_source"] == "vfr_hud"
    assert data["dive_time_s"] == pytest.approx(6)  # t=2 to t=8
    assert data["battery"]["drop_v"] == pytest.approx(0.5)
    assert data["battery"]["worst_sag_v"] == pytest.approx(0.5)
    assert data["battery"]["worst_sag_t_s"] == 5
    kinds = {e["kind"] for e in data["events"]}
    assert kinds == {"leak", "ekf"}


def test_threshold_option(dive_log, capsys):
    assert main([dive_log, "--json", "-t", "2"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["dive_time_s"] == pytest.approx(5)  # t=3 (3 m) to t=8 (0 m)
    assert len(data["dives"]) == 1


def test_csv_output(dive_log, tmp_path):
    out = tmp_path / "out.csv"
    assert main([dive_log, "--csv", str(out)]) == 0
    rows = list(csv.DictReader(open(out)))
    assert len(rows) == 20  # 10 depth samples + 10 battery samples
    depth_rows = [r for r in rows if r["depth_m"]]
    assert max(float(r["depth_m"]) for r in depth_rows) == pytest.approx(6)
    assert all(r["voltage_v"] == "" for r in depth_rows)
    assert rows[0]["depth_m"] == "0.0"  # not "-0.0"
    assert float(rows[0]["unix_time"]) == pytest.approx(1_800_000_000.0)


def test_log_without_depth_or_battery(tmp_path, capsys):
    path = tmp_path / "a.tlog"
    with TlogWriter(path) as w:
        w.heartbeat(0)
        w.heartbeat(3)
    assert main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "no VFR_HUD or GLOBAL_POSITION_INT" in out
    assert "no SYS_STATUS data" in out
    assert "events         none" in out
    assert "depth profile" not in out


def test_errors_exit_2(tmp_path, capsys):
    assert main([str(tmp_path / "missing.tlog")]) == 2
    assert "ardulog:" in capsys.readouterr().err
    path = tmp_path / "x.tlog"
    path.write_bytes(b"")
    assert main([str(path)]) == 2
    assert main([str(path), "-t", "0"]) == 2
