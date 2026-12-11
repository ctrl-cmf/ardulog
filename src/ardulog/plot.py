"""Optional PNG plot (needs matplotlib)."""


class PlotError(Exception):
    pass


def save(path, log):
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise PlotError("--plot needs matplotlib: pip install 'ardulog[plot]'") from exc

    volts = [(b.t, b.voltage) for b in log.battery if b.voltage is not None]
    panels = 1 + bool(volts)
    fig, axes = plt.subplots(panels, 1, sharex=True, figsize=(9, 3 * panels), squeeze=False)
    ax = axes[0][0]
    if log.depth:
        ax.plot([t for t, _ in log.depth], [d for _, d in log.depth], color="tab:blue")
    ax.invert_yaxis()
    ax.set_ylabel("depth (m)")
    ax.grid(alpha=0.3)
    if volts:
        bx = axes[1][0]
        bx.plot([t for t, _ in volts], [v for _, v in volts], color="tab:green")
        bx.set_ylabel("battery (V)")
        bx.grid(alpha=0.3)
    colours = {"leak": "tab:red", "failsafe": "tab:orange", "ekf": "tab:purple", "error": "tab:gray"}
    for event in log.events:
        for a in axes[:, 0]:
            a.axvline(event.t, color=colours.get(event.kind, "k"), linestyle="--", alpha=0.7)
    axes[-1][0].set_xlabel("time since first message (s)")
    ax.set_title(log.path.rsplit("/", 1)[-1])
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
