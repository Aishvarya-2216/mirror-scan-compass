"""Serve the checked-out Pages build over loopback with text compression."""

import gzip
import io
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class PreviewHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = Path(self.translate_path(self.path))
        if path.is_dir() and self.path.endswith("/"):
            path /= "index.html"

        encodings = self.headers.get("Accept-Encoding", "")
        if "gzip" not in encodings or path.suffix not in {".html", ".css", ".js", ".svg"}:
            return super().send_head()

        try:
            body = gzip.compress(path.read_bytes(), mtime=0)
        except OSError:
            return super().send_head()

        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(str(path)))
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)


if __name__ == "__main__":
    handler = partial(PreviewHandler, directory=sys.argv[1])
    with ThreadingHTTPServer(("127.0.0.1", 4173), handler) as server:
        server.serve_forever()
