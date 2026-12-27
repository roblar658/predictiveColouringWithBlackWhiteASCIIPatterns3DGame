"""Startpunkt for 3D ASCII-strand med palmer i moerk modus (svart-hvitt, null blinking)."""

import multiprocessing
import sys

from ascii_beach.app import AsciiBeachDarkApp


def _get_arg(args, flag, default, cast):
    if flag in args:
        idx = args.index(flag)
        if idx + 1 < len(args):
            try:
                return cast(args[idx + 1])
            except ValueError:
                return default
    return default


def main():
    multiprocessing.freeze_support()
    args = sys.argv[1:]

    rows = max(60, min(220, _get_arg(args, "--rows", 126, int)))
    font_px = max(2, min(16, _get_arg(args, "--font-size", 3, int)))
    use_cache = "--no-cache" not in args
    use_mp = "--single-thread" not in args
    start_micro = "--micro" in args or "--micro-color" in args

    app = AsciiBeachDarkApp(
        rows=rows,
        font_px=font_px,
        use_cache=use_cache,
        use_multiprocessing=use_mp,
        start_micro=start_micro,
    )
    app.run()


if __name__ == "__main__":
    main()
