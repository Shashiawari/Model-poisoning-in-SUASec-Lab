#code for ctf flags goes here

import argparse
import hmac
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .filesystem import STAGES, CHALLENGES

ASSETS = Path(__file__).parent / "ctf_assets"


UNIDESK_CATEGORY = "suasploitable"

STATIC = { # make sure to have them
    "/": ("ctf.html", "text/html"),
    "/ctf.css": ("ctf.css", "text/css"),
    "/ctf.js": ("ctf.js", "text/javascript"),
}


class CtfStore:
    #Reads flags from the lab db and sees what's been claimed.

    def __init__(self, data_dir):
        data_dir = Path(data_dir).resolve()

        self.control = data_dir / "private" / "private" / "control.sqlite3"
        self.claims = data_dir / "private" / "private" / "ctf-web.sqlite3"
        with self._claims_db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS claimed (stage TEXT PRIMARY KEY)"
            )

    def _claims_db(self):
        db = sqlite3.connect(self.claims, timeout=10)
        return db

    def flags(self):
        uri = self.control.as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=10) as db:
            return dict(db.execute("SELECT stage, value FROM flags"))

    def claimed(self):
        with self._claims_db() as db:
            return {row[0] for row in db.execute("SELECT stage FROM claimed")}

    def record(self, stage):
        with self._claims_db() as db:
            db.execute("INSERT OR IGNORE INTO claimed VALUES (?)", (stage,))

    def overview(self):
        flags = self.flags()
        claimed = self.claimed()
        challenges = []
        for stage in STAGES:
            if stage in flags:
                challenges.append(
                    {
                        "stage": stage,
                        "title": CHALLENGES[stage][0],
                        "description": CHALLENGES[stage][1],
                        "collected": stage in claimed,
                    }
                )
        return {
            "challenges": challenges,
            "types": [{"value": UNIDESK_CATEGORY, "label": "SUASploitable"}],
            "collected_count": sum(1 for c in challenges if c["collected"]),
            "total": len(challenges),
        }

    def claim(self, flag, category):
        if not isinstance(flag, str) or not flag.strip() or len(flag) > 200:
            return {"correct": False, "message": "Enter a flag to submit."}
        if category != UNIDESK_CATEGORY:
            return {"correct": False, "message": "Choose the SUASploitable flag type."}
        candidate = flag.strip()
        if candidate.lower().startswith("suasploitable-"):
            candidate = candidate[len("suasploitable-"):]
        flags = self.flags()
        matched = None
        for stage in STAGES:
            value = flags.get(stage)
            if value and hmac.compare_digest(candidate, value):
                matched = stage
        if matched is None:
            return {
                "correct": False,
                "message": "That flag is not valid. Solve the exercise to earn it.",
            }
        already = matched in self.claimed()
        self.record(matched)
        return {
            "correct": True,
            "already": already,
            "stage": matched,
            "message": (
                "Already collected: " + CHALLENGES[matched][0] + "."
                if already
                else "Correct! Collected '" + CHALLENGES[matched][0] + "'."
            ),
        }


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass

    def reply(self, status, payload, content_type="application/json; charset=utf-8"):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(raw)

    def _host_ok(self):
        host = self.headers.get("Host", "")
        if self.server.allow_lan:
            return True
        return host in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        )

    def do_GET(self):
        try:
            if not self._host_ok():
                return self.reply(403, {"error": "Invalid host."})
            path = urlparse(self.path).path
            if path in STATIC:
                name, kind = STATIC[path]
                return self.reply(
                    200, (ASSETS / name).read_bytes(), kind + "; charset=utf-8"
                )
            if path == "/api/flags":
                return self.reply(200, self.server.store.overview())
            self.reply(404, {"error": "Not found."})
        except Exception:
            self.reply(500, {"error": "Request failed."})

    def do_POST(self):
        try:
            if not self._host_ok():
                return self.reply(403, {"error": "Invalid host."})
            path = urlparse(self.path).path
            if path != "/api/claim":
                return self.reply(404, {"error": "Not found."})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply(415, {"error": "JSON is required."})
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                return self.reply(413, {"error": "Request too large."})
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                return self.reply(400, {"error": "Expected a JSON object."})
            return self.reply(
                200, self.server.store.claim(body.get("flag"), body.get("type"))
            )
        except (ValueError, TypeError, UnicodeError):
            self.reply(400, {"error": "Malformed request."})
        except Exception:
            self.reply(500, {"error": "Request failed."})


def make_server(data_dir, host="127.0.0.1", port=8002, allow_lan=False):
    if host != "127.0.0.1" and not allow_lan:
        raise ValueError("use --allow-lan to serve the CTF page to other devices")
    store = CtfStore(data_dir)
    if not store.control.exists():
        raise ValueError("Lab is not initialized; run the UniDesk app first.")
    server = ThreadingHTTPServer((host, port), Handler)
    server.store = store
    server.allow_lan = allow_lan
    return server


def main():
    parser = argparse.ArgumentParser(description="Run the UniDesk CTF page.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8002)
    parser.add_argument("--allow-lan", action="store_true")
    args = parser.parse_args()
    server = make_server(args.data_dir, args.host, args.port, args.allow_lan)
    print(f"UniDesk CTF: http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

