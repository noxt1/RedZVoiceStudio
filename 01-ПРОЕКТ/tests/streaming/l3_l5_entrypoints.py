"""L3-L5 entry points - deliberately NOT RUN in this work package.

L3 needs a pinned real model on the GPU, L4 a physical T7 acoustic route, L5
checkpointed soak runs plus owner listening. ``FakeTTSBackend`` is an L1/L2
instrument only and never substitutes any of them. These entry points exist so
a future GPU/hardware window has one documented starting place - and so a test
can assert that nobody claims those levels from a synthetic run.
"""

from __future__ import annotations

import argparse
import json
import sys

LEVEL_STATUS = {
    "L3": {
        "level": "L3",
        "name": "real GPU inference",
        "status": "NOT RUN",
        "requires": "pinned real model on the RTX 5080 + coordinator GPU window",
        "owner": "coordinator",
        "not_proven_by_l1_l2": ("real model speed, TTFA, RTF, VRAM/RAM, "
                                "cancel granularity on real compute"),
    },
    "L4": {
        "level": "L4",
        "name": "physical T7 / end-to-end playback",
        "status": "NOT RUN",
        "requires": ("real audio device + audible acoustic route + "
                     "owner present"),
        "owner": "coordinator + owner",
        "not_proven_by_l1_l2": ("audible start, route latency, "
                                "end-to-end latency"),
    },
    "L5": {
        "level": "L5",
        "name": "long soak / human listening",
        "status": "NOT RUN",
        "requires": "checkpointed 30/60-min runs + owner listening",
        "owner": "owner",
        "not_proven_by_l1_l2": ("drift, leaks, preference, statistical "
                                "quality from small N"),
    },
}


def status() -> dict:
    """A copy of the not-run registry (never mutates the module constant)."""
    return json.loads(json.dumps(LEVEL_STATUS))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--status", action="store_true",
                       help="print the not-run status of L3-L5")
    group.add_argument("--run", choices=tuple(LEVEL_STATUS),
                       help="refused here: these levels need a hardware window")
    args = parser.parse_args(argv)
    if args.status:
        print(json.dumps(LEVEL_STATUS, indent=2, ensure_ascii=False))
        return 0
    entry = LEVEL_STATUS[args.run]
    print(f"{args.run} is NOT RUN in this work package: {entry['requires']}. "
          "FakeTTSBackend is L1/L2 only and never substitutes it.",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
