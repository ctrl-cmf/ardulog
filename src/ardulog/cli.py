"""Command line interface."""

import argparse
import json
import sys

from . import __version__, plot, report
from .parse import DEPTH_SOURCES, LogError, read
from .summary import summarise


def build_parser():
    p = argparse.ArgumentParser(
        prog="ardulog", description="Summarise an ArduSub tlog: depth, dive time, battery and events."
    )
    p.add_argument("log", help="path to a .tlog file")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    p.add_argument("--csv", metavar="FILE", help="write depth and battery samples to FILE")
    p.add_argument("--plot", metavar="FILE", help="save depth and battery plots to a PNG (needs matplotlib)")
    p.add_argument(
        "-t", "--threshold", type=float, default=0.5, metavar="M",
        help="depth in metres that counts as being under water (default 0.5)",
    )
    p.add_argument(
        "--depth-source", choices=DEPTH_SOURCES, default="auto",
        help="which message to take depth from (default: VFR_HUD, else GLOBAL_POSITION_INT)",
    )
    p.add_argument("--version", action="version", version=f"ardulog {__version__}")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.threshold <= 0:
        print("ardulog: --threshold must be positive", file=sys.stderr)
        return 2
    try:
        log = read(args.log, args.depth_source)
        summary = summarise(log, args.threshold)
        if args.csv:
            report.write_csv(args.csv, log)
        if args.plot:
            plot.save(args.plot, log)
    except (LogError, plot.PlotError, OSError) as exc:
        print(f"ardulog: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report.as_dict(args.log, summary, args.threshold), indent=2))
    else:
        print(report.text(args.log, summary, args.threshold))
        if log.depth and summary.max_depth > 0:
            print()
            print(report.profile_text(log.depth))
    return 0
