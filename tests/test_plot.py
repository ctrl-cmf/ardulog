import pytest

from ardulog.cli import main
from synth import TlogWriter

pytest.importorskip("matplotlib")


def test_plot_writes_png(tmp_path):
    log = tmp_path / "a.tlog"
    with TlogWriter(log) as w:
        for t in range(10):
            w.vfr_hud(t, t)
            w.sys_status(t, volts=16 - 0.1 * t)
        w.statustext(4, "Leak detected", 2)
    out = tmp_path / "a.png"
    assert main([str(log), "--plot", str(out)]) == 0
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_plot_without_battery(tmp_path):
    log = tmp_path / "a.tlog"
    with TlogWriter(log) as w:
        for t in range(5):
            w.vfr_hud(t, t)
    out = tmp_path / "a.png"
    assert main([str(log), "--plot", str(out)]) == 0
    assert out.stat().st_size > 0


def test_plot_unwritable_path_is_an_error(tmp_path, capsys):
    log = tmp_path / "a.tlog"
    with TlogWriter(log) as w:
        w.vfr_hud(0, 1)
    assert main([str(log), "--plot", str(tmp_path / "no" / "dir" / "a.png")]) == 2
    assert "ardulog:" in capsys.readouterr().err
