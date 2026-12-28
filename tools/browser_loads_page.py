"""Open a local page with the installer's own function and report whether a real browser loaded it.

The page asks a small server on this computer for a picture, so a request proves that the page was displayed.
"""

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import host  # noqa: E402

loaded, agents = threading.Event(), []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        agents.append(self.headers.get("User-Agent", "unknown"))
        self.send_response(204)
        self.end_headers()
        loaded.set()

    def log_message(self, *_):
        pass


server = HTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as folder:
    page = Path(folder) / "a page with spaces.html"
    page.write_text(f'<title>Check</title><img src="http://127.0.0.1:{server.server_port}/loaded">', encoding="utf-8")
    opened = host.open_page(page, host.detect_platform()[0])
    print("Opened:", opened, "| Browser loaded the page:", agents[0] if loaded.wait(60) else "not seen")
