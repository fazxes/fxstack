#!/usr/bin/env python3
"""A TCP proxy that adds delay, for slow-network scenarios.

Usage: delay_proxy.py --target HOST:PORT [--port N] [--delay S] [--first-byte S] [--drop-after BYTES] [--port-file PATH]

Every connection to --port is forwarded to --target. Each chunk in either
direction waits --delay seconds; the first chunk from the target waits
--first-byte seconds instead. --drop-after closes both sides once that many
bytes came back from the target. --port 0 picks a free port; the chosen port is
printed as `port=<n>` and written to --port-file when given. Standard library only.
"""

import argparse
import socket
import sys
import threading
import time


def pipe(src, dst, delay, first, limit, counter):
    started = False
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            time.sleep(first if (first is not None and not started) else delay)
            started = True
            if limit is not None:
                room = limit - counter[0]
                if room <= 0:
                    break
                data = data[:room]
            dst.sendall(data)
            counter[0] += len(data)
            if limit is not None and counter[0] >= limit:
                break
    except OSError:
        pass
    finally:
        for s in (src, dst):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()


def serve(opts) -> None:
    host, port = opts.target.rsplit(":", 1)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", opts.port))
    listener.listen(64)
    chosen = listener.getsockname()[1]
    print(f"port={chosen}", flush=True)
    if opts.port_file:
        with open(opts.port_file, "w") as handle:
            handle.write(f"{chosen}\n")
    while True:
        client, _ = listener.accept()
        try:
            upstream = socket.create_connection((host, int(port)), timeout=30)
        except OSError:
            client.close()
            continue
        upstream.settimeout(None)
        back = [0]
        threading.Thread(target=pipe, args=(client, upstream, opts.delay, None, None, [0]), daemon=True).start()
        threading.Thread(target=pipe, args=(upstream, client, opts.delay, opts.first_byte, opts.drop_after, back), daemon=True).start()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="A TCP proxy that adds delay.")
    p.add_argument("--target", required=True)
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--delay", type=float, default=0.5)
    p.add_argument("--first-byte", type=float)
    p.add_argument("--drop-after", type=int)
    p.add_argument("--port-file")
    opts = p.parse_args(argv)
    try:
        serve(opts)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
