"""Loopback-only dashboard. The journal, configuration and source are never served."""
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import app

class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ('/', '/index.html'):
            return self.send_error(404)
        try:
            data = (app.ROOT / 'data/market/index.html').read_bytes()
        except FileNotFoundError:
            return self.send_error(503, 'Waiting for the first scan')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(data)

if __name__ == '__main__':
    os.environ.pop('DISCORD_WEBHOOK', None)
    with ThreadingHTTPServer(('127.0.0.1', 8787), Dashboard) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        raise SystemExit(app.run(live=True, watch=True))
