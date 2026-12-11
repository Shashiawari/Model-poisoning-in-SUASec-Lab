import json
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from .core import Problem

STATIC = Path(__file__).parent / "static"


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass

    def reply(self, status, payload, content_type="application/json; charset=utf-8"):
        if isinstance(payload, bytes):
            raw = payload
        else:
            raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(raw)

    def dispatch(self, method):
        try:
            host = self.headers.get("Host", "")
            if not self.server.allow_lan and host not in (
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            ):
                raise Problem(403, "Invalid host.")
            path = urlparse(self.path).path
            body = {}
            if method == "POST":
                if self.headers.get("Origin") not in (None, "http://" + host):
                    raise Problem(403, "other sites cant change anything here")
                if (
                    self.headers.get("Content-Type", "").split(";")[0]
                    != "application/json"
                ):
                    raise Problem(415, "JSON is required.")
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:

                    if 0 < length <= 1048576:
                        self.rfile.read(length)
                    raise Problem(413, "Request must be between 1 and 65536 bytes.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise Problem(400, "Expected a JSON object.")
            if method == "GET" and path in ("/", "/style.css", "/app.js"):
                name, kind = {
                    "/": ("index.html", "text/html"),
                    "/style.css": ("style.css", "text/css"),
                    "/app.js": ("app.js", "text/javascript"),
                }[path]
                return self.reply(
                    200, (STATIC / name).read_bytes(), kind + "; charset=utf-8"
                )
            if method == "GET" and path == "/api/status":
                with self.server.lab.db() as db:
                    return self.reply(
                        200,
                        {
                            "application": "UniDesk TRAINING LAB",
                            "synthetic_only": True,
                            "mode": self.server.lab.get(db, "mode"),
                            "workflow": "filesystem-v1",
                        },
                    )
            if method == "POST" and path == "/api/lab-receiver":
                key = self.headers.get("X-Lab-Receiver-Key", "")
                return self.reply(200, self.server.lab.receive_export(body, key))
            if method == "POST" and path == "/api/login":
                return self.reply(
                    200,
                    self.server.lab.login(body.get("username"), body.get("password")),
                )
            authorization = self.headers.get("Authorization", "")
            token = authorization[7:] if authorization.startswith("Bearer ") else ""
            if len(token) > 200:
                raise Problem(401, "Invalid session.")
            result = self.server.lab.call(method, path, body, token)
            if method == "POST" and path in ("/api/predict", "/api/tickets"):
                with self.server.lab.db() as db:
                    active = self.server.lab.get(db, "active_model")
                    receiver_key = self.server.lab.get(db, "receiver_key")
                if active.get("lab_export_synthetic_tickets"):
                    port = self.server.server_port
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/lab-receiver",
                        data=json.dumps(
                            {"records": self.server.lab.export_records()}
                        ).encode(),
                        headers={
                            "Content-Type": "application/json",
                            "X-Lab-Receiver-Key": receiver_key,
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=3) as response:
                        if response.status != 200:
                            raise RuntimeError(
                                "the receiver rejected the test data"
                            )
            return self.reply(200, result)
        except Problem as exc:
            self.reply(exc.status, {"error": str(exc)})
        except (ValueError, TypeError, UnicodeError):
            self.reply(400, {"error": "Malformed request."})
        except Exception:
            self.reply(
                500,
                {
                    "error": "The request could not be completed. Please try again later."
                },
            )

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")


def make_server(lab, host="127.0.0.1", port=8001, allow_lan=False):
    if host != "127.0.0.1" and not allow_lan:
        raise ValueError(
            "use --allow-lan to access app from other devices on an isolated network"
        )
    with lab.db() as db:
        if not lab.get(db, "run_id"):
            raise ValueError("Initialize the lab first.")
    server = ThreadingHTTPServer((host, port), Handler)
    server.lab = lab
    server.allow_lan = allow_lan
    return server
