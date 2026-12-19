#!/usr/bin/env python3
"""Local HTTP server for synthetic career website test fixtures.

Serves the fixture files on localhost so Playwright can navigate to them
using http:// URLs (required for some APIs like service workers and
localStorage in certain browsers).
"""
import http.server
import os
import socket
import sys
from http.server import ThreadingHTTPServer

FIXTURES_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "fixtures"
)

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=FIXTURES_DIR, **kwargs)


class DualStackServer(ThreadingHTTPServer):
    allow_reuse_address = True
    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except OSError:
            pass
        super().server_bind()


if __name__ == "__main__":
    os.chdir(FIXTURES_DIR)
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        ThreadingHTTPServer.allow_reuse_address = True
        httpd = ThreadingHTTPServer(("::", PORT), Handler)
    with httpd:
        print("[OK] Synthetic fixtures server running on port " + str(PORT))
        print("[OK] Serving from: " + FIXTURES_DIR)
        print("[OK] Press Ctrl+C to stop")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n[OK] Server stopped")
            sys.exit(0)