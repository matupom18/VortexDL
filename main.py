#!/usr/bin/env python3
"""VortexDL: click through Vortex + Nexus "slow download" automatically.

    python main.py --vortex --keep-windows

Vortex mode with windows left in place is the only mode, so both flags are
accepted for compatibility with NexusAutoDL and change nothing.
"""

from __future__ import annotations

import argparse
import logging
import sys


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--vortex", action="store_true", help="always on (accepted for compatibility)")
    p.add_argument("--keep-windows", action="store_true", help="always on: windows are never moved")
    p.add_argument("--split", action="store_true",
                   help="browser left, Vortex right, on monitor 2 if there is one")
    p.add_argument("--browser", choices=["chrome", "firefox", "edge"],
                   help="with --split: launch this browser if it isn't open")
    p.add_argument("--verbose", action="store_true", help="debug logging")
    p.add_argument("--min-matches", type=int, default=8, help="SIFT matches needed for the Vortex button (8)")
    p.add_argument("--ratio", type=float, default=0.75, help="Lowe ratio test threshold (0.75)")
    p.add_argument("--click-delay", type=float, default=2.0, help="seconds between scan passes (2.0)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if sys.platform != "win32":
        sys.exit("VortexDL needs Windows.")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(), logging.FileHandler("vortexdl.log", encoding="utf-8")],
    )
    log = logging.getLogger("vortexdl")

    from desktop import Desktop, keep_awake, split_screen
    from detector import Detector
    from scanner import Scanner

    if args.browser and not args.split:
        sys.exit("--browser needs --split")
    if args.split:
        split_screen(args.browser)

    scanner = Scanner(Desktop(), Detector(args.min_matches, args.ratio), args.click_delay)
    log.info("Scanning... (Ctrl+C to stop)")
    try:
        with keep_awake():
            scanner.run()
    except KeyboardInterrupt:
        log.info("Stopped. Total clicks: %d", scanner.clicks)


if __name__ == "__main__":
    main()
