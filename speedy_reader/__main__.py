"""Entry point for Speedy Reader."""

import argparse
import asyncio
import sys
from pathlib import Path

from .config import Config
from .app import SpeedyReaderApp, run_headless_refresh, run_import


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        prog="speedy-reader",
        description="A fast RSS reader with AI summaries",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Refresh all feeds and exit (headless mode)",
    )
    parser.add_argument(
        "--import",
        dest="import_file",
        metavar="FILE",
        help="Import OPML file and exit",
    )
    args = parser.parse_args()

    # Load configuration
    config = Config.load()

    # Handle headless modes
    if args.refresh:
        asyncio.run(run_headless_refresh(config))
        return 0

    if args.import_file:
        path = Path(args.import_file).expanduser()
        if not path.exists():
            print(f"Error: File not found: {path}", file=sys.stderr)
            return 1
        asyncio.run(run_import(config, path))
        return 0

    # Run TUI
    app = SpeedyReaderApp(config)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
