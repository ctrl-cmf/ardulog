# ardulog

Command line summary of an ArduSub tlog: how deep the dive went, how long it
lasted, how far the battery voltage sagged, and what EKF, leak and failsafe
events were logged. Built on pymavlink.

I wrote it because after a pool or sea dive I mostly want to know "did anything
go wrong, and how hard did I push the battery", and opening the whole log in a
GCS is slow for that.

## Install

```
pip install .            # add ".[plot]" for the --plot option
```

Needs Python 3.10+ and pymavlink.

## Quick example

This is a synthetic log (see `examples/make_demo_log.py`), not a real dive:

```
$ ardulog demo.tlog
ardulog 0.1.0: demo.tlog

duration       0:10:00
armed          0:08:12

depth source   VFR_HUD
max depth      8.00 m at 0:04:30
dive time      0:06:46  (1 dive deeper than 0.5 m)
  #1  0:01:10 - 0:07:56  (0:06:46)  max 8.00 m

battery        301 samples
  start        16.18 V
  lowest       14.40 V at 0:10:00
  end          14.40 V
  drop         1.78 V from start to lowest
  worst sag    0.69 V at 0:03:24, 15.0 A (vs the previous 30 s)
  peak current 15.0 A at 0:03:22
  lowest left  50 %

events         5
  0:04:10  leak      Leak detected (x2)
  0:05:00  ekf       EKF horizontal velocity lost
  0:05:00  ekf       EKF vertical velocity lost
  0:05:10  ekf       EKF horizontal velocity regained
  0:05:10  ekf       EKF vertical velocity regained

depth profile (0 to 8.0 m, one column is 10 s)
  |       ..::--==+++****##########****+++==--::..             |
```

Options:

```
ardulog dive.tlog --json            # same numbers as JSON
ardulog dive.tlog --csv dive.csv    # depth and battery samples, one row each
ardulog dive.tlog --plot dive.png   # depth and battery with events marked
ardulog dive.tlog -t 1.0            # count only depth below 1 m as a dive
```

Exit code is 0 on success and 2 if the file can't be read or has no MAVLink
messages in it.

## What it reads

- Depth: `VFR_HUD.alt` (depth is minus the altitude, as ArduSub reports the
  surface as 0), or `GLOBAL_POSITION_INT.relative_alt` if there is no
  `VFR_HUD`. Force one with `--depth-source`.
- Battery: `SYS_STATUS` voltage, current and remaining charge. Fields the
  autopilot marks as invalid are skipped.
- Events:
  - `STATUSTEXT` containing "leak", "ekf", "failsafe", "lost manual control",
    "low battery" or "crash", plus anything else at error severity or worse.
  - `EKF_STATUS_REPORT` flags for attitude, velocity and position that go from
    set to unset (and back).
  - A vehicle `HEARTBEAT` changing to `CRITICAL` or `EMERGENCY`.
- Armed time: vehicle `HEARTBEAT` armed flag.

Times are measured from the first message in the file, using the timestamps
the GCS wrote into the tlog.

## How the numbers are worked out

- A dive starts at the first sample deeper than the threshold (0.5 m by
  default) and ends at the first sample shallower than half of it, so waves at
  the surface don't split one dive into many. Dive time is the sum of the dives.
- `drop` is the start voltage (median of the first 10 s of samples) minus the
  lowest voltage. It includes normal discharge.
- `worst sag` is the biggest fall of a sample below the highest voltage in the
  previous 30 s. It is meant to pick out load sag from thrusters, which
  recovers, and mostly ignore slow discharge. A fall slower than 30 s would be
  missed, and a 30 s window is my choice rather than anything standard.
- Repeats of the same event within 10 s are merged and shown as `(xN)`.

## Limitations

- tlog only. ArduPilot dataflash `.bin` logs are not supported.
- Reads one vehicle. Messages from system 255 (the GCS) are ignored.
- Needs the matching messages to be in the log: a tlog that was recorded
  without `VFR_HUD` or `SYS_STATUS` streams will show nothing for them.
- `BATTERY_STATUS` is not read, and neither are separate pressure sensors such
  as `SCALED_PRESSURE2`.
- Chunked `STATUSTEXT` messages (long text split over several packets) are not
  reassembled, so each chunk is treated as a separate message.
- Event matching is by keyword, so text I haven't seen in a log won't be
  recognised unless it is error severity or worse.
- Only tested against synthetic logs written with pymavlink, not many real dives.

## Tests

```
pip install -e ".[test]"
pytest
```

The tests build small tlogs on the fly with pymavlink (`tests/synth.py`), so
there are no binary files in the repo.

## License

MIT
