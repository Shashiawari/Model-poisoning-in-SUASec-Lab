#!/usr/bin/python3
"""

  http://127.0.0.1:18773  -> app   (VM :8001 via host :18775)
  http://127.0.0.1:18779  -> ctf   (VM :8002 via host :18777)

Run:  python3 -I unidesk-embed-proxy.py
"""
import http.server
import socketserver
import threading
import urllib.request
import urllib.error

WA_ORIGIN = "http://play.workadventure.localhost"
# Origins allowed to frame the app 
FRAME_ANCESTORS = "frame-ancestors {} http://localhost:18773 http://localhost:18779".format(WA_ORIGIN)

HOP = {"host", "content-length", "connection", "accept-encoding",
       "transfer-encoding", "content-encoding", "keep-alive"}


def make_handler(target):
    class Proxy(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _do(self):
            length = int(self.headers.get("Content-Length", 0) or 0)
            body = self.rfile.read(length) if length else None
            req = urllib.request.Request(target + self.path, data=body, method=self.command)
            for k, v in self.headers.items():
                if k.lower() not in HOP:
                    req.add_header(k, v)
            req.add_header("Accept-Encoding", "identity")
            try:
                resp = urllib.request.urlopen(req, timeout=30)
                status, data, headers = resp.status, resp.read(), resp.getheaders()
            except urllib.error.HTTPError as e:
                status, data, headers = e.code, e.read(), list(e.headers.items())
            except Exception as e:
                self.send_response(502)
                self.end_headers()
                self.wfile.write(("proxy error: %s" % e).encode())
                return
            self.send_response(status)
            for k, v in headers:
                kl = k.lower()
                if kl in HOP:
                    continue
                if kl == "x-frame-options":
                    continue
                if kl == "content-security-policy":
                    v = v.replace("frame-ancestors 'none'", FRAME_ANCESTORS)
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _do

        def log_message(self, *a):
            pass
    return Proxy


def serve(port, target):
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", port), make_handler(target))
    print("proxy :%d -> %s" % (port, target), flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    threading.Thread(target=serve, args=(18773, "http://127.0.0.1:18775"), daemon=True).start()
    serve(18779, "http://127.0.0.1:18777")
