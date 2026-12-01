#!/usr/bin/env python3
"""An HTTP server that misbehaves on purpose, for fault scenarios.

Usage: bad_http_server.py --mode MODE [--port N] [--delay S] [--status N] [--body TEXT] [--port-file PATH]

Modes:
  ok         200 with --body (default {"ok": true})
  hang       accept the request and never answer
  slow       wait --delay seconds, then answer like ok
  trickle    send the body one byte every --delay seconds
  truncate   promise a Content-Length, send half the body, close
  bad-json   200 with a body that is not valid JSON
  status     answer --status (401, 429, 500, 503, ...); 429 carries Retry-After: 1
  close      read the request and close the connection without answering
  sse-cut    start a text/event-stream, send one event, then close mid-stream

--port 0 picks a free port. The chosen port is printed as `port=<n>` and written
to --port-file when given. Every request is logged to stderr as `request <method> <path>`.
Standard library only.
"""

import argparse
import http.server
import json
import socketserver
import sys
import time


def make_handler(opts):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _read_body(self):
            length = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(length) if length else b""

        def _answer(self, code, body: bytes, ctype="application/json", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

        def handle_any(self):
            self._read_body()
            print(f"request {self.command} {self.path}", file=sys.stderr, flush=True)
            mode, body = opts.mode, opts.body.encode()
            if mode == "ok":
                self._answer(200, body)
            elif mode == "hang":
                while True:
                    time.sleep(3600)
            elif mode == "slow":
                time.sleep(opts.delay)
                self._answer(200, body)
            elif mode == "trickle":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                for b in body:
                    self.wfile.write(bytes([b]))
                    self.wfile.flush()
                    time.sleep(opts.delay)
            elif mode == "truncate":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[: max(1, len(body) // 2)])
                self.wfile.flush()
                self.close_connection = True
                self.connection.close()
            elif mode == "bad-json":
                self._answer(200, b'{"ok": tru')
            elif mode == "status":
                extra = {"Retry-After": "1"} if opts.status == 429 else None
                self._answer(opts.status, json.dumps({"error": f"status {opts.status}"}).encode(), extra=extra)
            elif mode == "close":
                self.close_connection = True
                self.connection.close()
            elif mode == "sse-cut":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b"data: {\"part\": 1}\n\n")
                self.wfile.flush()
                self.close_connection = True
                self.connection.close()

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any

    return Handler


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="An HTTP server that misbehaves on purpose.")
    p.add_argument("--mode", required=True, choices=["ok", "hang", "slow", "trickle", "truncate", "bad-json", "status", "close", "sse-cut"])
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--delay", type=float, default=2.0)
    p.add_argument("--status", type=int, default=500)
    p.add_argument("--body", default='{"ok": true}')
    p.add_argument("--port-file")
    opts = p.parse_args(argv)
    server = Server(("127.0.0.1", opts.port), make_handler(opts))
    port = server.server_address[1]
    print(f"port={port}", flush=True)
    if opts.port_file:
        with open(opts.port_file, "w") as handle:
            handle.write(f"{port}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
