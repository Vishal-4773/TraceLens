"""TraceLens desktop entry point."""

import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="TraceLens | Local activity and model review")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--interview", action="store_true", help="Isolated installer and ML demo")
    modes.add_argument(
        "--demo", action="store_true", help="Run the isolated digit release exercise"
    )
    parser.add_argument(
        "--folder",
        type=Path,
        default=Path.home() / "TraceLab",
        help="Monitor files directly in this folder",
    )
    parser.add_argument("--profile", default="default", help="Activity baseline name")
    parser.add_argument(
        "--audit", action="store_true", help="Read 4663 events when auditing is already configured"
    )
    args = parser.parse_args()
    try:
        from tracelens.ui import FONT, STYLE, G, W

        if args.interview:
            from tracelens.protection import Interview
        elif args.demo:
            from tracelens.lab import ReleaseLab
        else:
            from tracelens.dashboard import Dashboard
    except ImportError as exc:
        sys.exit(f"{exc}\nUse py -m pip install -r requirements.txt in this folder.")
    app = W.QApplication([sys.argv[0]])
    app.setApplicationName("TraceLens")
    app.setStyle("Fusion")
    app.setFont(G.QFont(FONT, 10))
    app.setStyleSheet(STYLE)
    if args.interview:
        win = Interview()
    elif args.demo:
        win = ReleaseLab()
    else:
        win = Dashboard(args.folder.expanduser().resolve(), args.profile, args.audit)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
