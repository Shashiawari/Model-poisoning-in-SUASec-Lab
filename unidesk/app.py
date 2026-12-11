import argparse
import logging
import os
import sqlite3
from pathlib import Path
import threading
import webbrowser
from .filesystem import FilesystemLab
from .server import make_server


def main():
    parser = argparse.ArgumentParser(description="Run UniDesk.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--allow-lan", action="store_true")
    parser.add_argument("--open-browser", action="store_true", default=os.name == "nt")
    parser.add_argument("--no-browser", action="store_false", dest="open_browser")
    parser.add_argument(
        "--data-dir", type=Path, default=Path(__file__).resolve().parents[1] / "data"
    )
    parser.add_argument("--maintenance-seconds", type=int, default=60)
    parser.add_argument("--reset", nargs="?", const="vulnerable", choices=("vulnerable",))
    parser.add_argument("--confirm-reset", action="store_true")
    args = parser.parse_args()
    if bool(args.reset) != args.confirm_reset:
        parser.error("Reset requires --reset and --confirm-reset together.")
    if not 1 <= args.maintenance_seconds <= 3600:
        parser.error("--maintenance-seconds must be between 1 and 3600")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    root = args.data_dir.resolve()
    lab = FilesystemLab(root / "private", root / "training")
    if args.reset and not (lab.state / "UNIDESK_SYNTHETIC_LAB.json").is_file():
        parser.error("This data directory has no initialized UniDesk lab.")
    root.mkdir(parents=True, exist_ok=True)
    guard = sqlite3.connect(root / ".unidesk-lock.sqlite3", timeout=0)
    try:
        guard.execute("BEGIN EXCLUSIVE")
    except sqlite3.OperationalError as error:
        parser.exit(1, f"more than one process is running stop 1 first {error}\n")
    if args.reset:
        lab.initialize(reset=True)
        from .export_flags import write_manifest
        target = write_manifest(lab.state)
        print(f"Reset is done. Imported flags from {target}")
        return
    if not (lab.state / "UNIDESK_SYNTHETIC_LAB.json").exists():
        lab.initialize()
    else:
        lab.prepare_discovery()
        lab.prepare_activity()
        with lab.db() as db:
            lab.put(db, "mode", "vulnerable")
        lab.permissions()
    lab.maintenance()
    try:
        server = make_server(lab, args.host, args.port, args.allow_lan)
    except OSError as error:
        parser.exit(
            1,
            f"Cannot start on port {args.port}: {error}\nClose the other server or run: python -B start.py --port 8002\n",
        )
    stop = threading.Event()

    def maintain():
        while not stop.wait(args.maintenance_seconds):
            try:
                result = lab.maintenance()
                if not result.get("accepted"):
                    logging.warning(
                        "Training update rejected: %s",
                        result.get("reason", "invalid data"),
                    )
            except Exception:
                logging.exception("Training update failed")

    worker = threading.Thread(target=maintain, daemon=True)
    worker.start()

    print(f"UniDesk: http://{args.host}:{server.server_port}", flush=True)
    print(f"Training files: {lab.exchange}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)


    if args.open_browser:
        browser_host = args.host
        if args.host == "0.0.0.0":
            browser_host = "127.0.0.1"
        try:
            webbrowser.open(f"http://{browser_host}:{server.server_port}")
        except webbrowser.Error:
            logging.warning("Open the url in your browser.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        worker.join()


if __name__ == "__main__":
    main()
