#!/usr/bin/env python3
"""Minimal authenticated upload endpoint for vv2 installers.

Streams a raw POST body to a temporary file and atomically moves it into the
download directory. Runs behind nginx on 127.0.0.1.

    curl -X POST --data-binary @vv2-Setup.exe \
         -H "Authorization: Bearer $VV2_UPLOAD_TOKEN" \
         "http://127.0.0.1:8765/upload?target=vv2-Setup-offline.exe"
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ALLOWED_TARGETS = {"vv2-Setup.exe", "vv2-Setup-offline.exe", "build-log.txt"}
MAX_BYTES = 8 * 1024**3


class UploadHandler(BaseHTTPRequestHandler):
    server_version = "vv2-upload/0.1"
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        url = urlparse(self.path)
        if url.path != "/upload":
            return self._send(404, {"error": "not found"})

        token = os.environ.get("VV2_UPLOAD_TOKEN", "")
        header = self.headers.get("Authorization", "")
        supplied = header[7:] if header.startswith("Bearer ") else ""
        if not token or not hmac.compare_digest(token, supplied):
            return self._send(401, {"error": "unauthorized"})

        target = (parse_qs(url.query).get("target") or ["vv2-Setup-offline.exe"])[0]
        if target not in ALLOWED_TARGETS:
            return self._send(400, {"error": "invalid target"})

        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._send(411, {"error": "Content-Length required"})
        if length <= 0 or length > MAX_BYTES:
            return self._send(413, {"error": "invalid size"})

        directory = Path(os.environ.get("VV2_UPLOAD_DIR", "."))
        directory.mkdir(parents=True, exist_ok=True)
        final = directory / target
        temp = final.with_suffix(final.suffix + ".part")

        digest = hashlib.sha256()
        remaining = length
        with temp.open("wb") as handle:
            while remaining:
                chunk = self.rfile.read(min(1024 * 1024, remaining))
                if not chunk:
                    temp.unlink(missing_ok=True)
                    return self._send(400, {"error": "incomplete body"})
                handle.write(chunk)
                digest.update(chunk)
                remaining -= len(chunk)

        os.replace(temp, final)
        checksum = digest.hexdigest()
        final.with_suffix(final.suffix + ".sha256").write_text(
            f"{checksum}  {target}\n", encoding="ascii"
        )
        self._send(200, {"ok": True, "file": target, "bytes": length, "sha256": checksum})

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[upload] {self.address_string()} {fmt % args}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), UploadHandler)
    print(f"vv2 upload endpoint on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
