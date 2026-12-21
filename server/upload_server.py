#!/usr/bin/env python3
"""Minimal authenticated upload endpoint for vv2 installers.

Streams a raw POST body to a temporary file and atomically moves it into the
download directory. Large installers can be sent in parts:

    curl -X POST --data-binary @part.bin \
         -H "Authorization: Bearer $VV2_UPLOAD_TOKEN" \
         "http://127.0.0.1:8765/upload?target=vv2-Setup-offline.exe&part=0&total=42&size=123456789"

Parts are staged and assembled once every part has arrived.

Runs behind nginx on 127.0.0.1.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ALLOWED_TARGETS = {"vv2-Setup.exe", "vv2-Setup-offline.exe", "version.json", "build-log.txt"}
MAX_BYTES = 8 * 1024**3
MAX_PARTS = 512


class UploadHandler(BaseHTTPRequestHandler):
    server_version = "vv2-upload/0.2"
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

        params = parse_qs(url.query)
        target = (params.get("target") or ["vv2-Setup-offline.exe"])[0]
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

        part = total = size = None
        if "part" in params:
            try:
                part = int(params["part"][0])
                total = int(params["total"][0])
                size = int(params["size"][0]) if "size" in params else 0
            except (ValueError, IndexError):
                return self._send(400, {"error": "invalid part parameters"})
            if not (0 <= part < total <= MAX_PARTS):
                return self._send(400, {"error": "invalid part range"})

        if part is None:
            temp = final.with_suffix(final.suffix + ".part")
            checksum = self._receive(length, temp)
            if checksum is None:
                return
            os.replace(temp, final)
            final.with_suffix(final.suffix + ".sha256").write_text(
                f"{checksum}  {target}\n", encoding="ascii"
            )
            return self._send(
                200, {"ok": True, "file": target, "bytes": length, "sha256": checksum}
            )

        staging = directory / ".staging" / target
        staging.mkdir(parents=True, exist_ok=True)
        part_path = staging / f"{part:05d}"
        temp = part_path.with_suffix(".tmp")
        checksum = self._receive(length, temp)
        if checksum is None:
            return
        os.replace(temp, part_path)

        received = sum(1 for path in staging.iterdir() if path.name.isdigit())
        if received < total:
            return self._send(
                200,
                {
                    "ok": True,
                    "part": part,
                    "received": received,
                    "total": total,
                    "sha256": checksum,
                },
            )

        try:
            assembled, digest = self._assemble(staging, final, total, size or 0)
        except Exception as exc:  # noqa: BLE001 - reported to the client
            return self._send(500, {"error": str(exc)})
        final.with_suffix(final.suffix + ".sha256").write_text(
            f"{digest}  {target}\n", encoding="ascii"
        )
        self._send(
            200,
            {
                "ok": True,
                "file": target,
                "bytes": assembled,
                "sha256": digest,
                "assembled": True,
            },
        )

    def _receive(self, length: int, destination: Path) -> str | None:
        """Stream the request body to a file; returns sha256 or None on error."""
        digest = hashlib.sha256()
        remaining = length
        try:
            with destination.open("wb") as handle:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ConnectionError("client closed the connection early")
                    handle.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
        except Exception as exc:  # noqa: BLE001 - incomplete upload
            destination.unlink(missing_ok=True)
            self._send(400, {"error": f"incomplete body: {exc}"})
            return None
        return digest.hexdigest()

    @staticmethod
    def _assemble(
        staging: Path, final: Path, total: int, expected_size: int
    ) -> tuple[int, str]:
        digest = hashlib.sha256()
        size = 0
        temp = final.with_suffix(final.suffix + ".assembling")
        try:
            with temp.open("wb") as out:
                for index in range(total):
                    part_path = staging / f"{index:05d}"
                    if not part_path.exists():
                        raise FileNotFoundError(f"missing part {index}")
                    with part_path.open("rb") as handle:
                        while True:
                            chunk = handle.read(1024 * 1024)
                            if not chunk:
                                break
                            out.write(chunk)
                            digest.update(chunk)
                            size += len(chunk)
            if expected_size and size != expected_size:
                raise ValueError(f"size mismatch: got {size}, expected {expected_size}")
            os.replace(temp, final)
        finally:
            temp.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
        return size, digest.hexdigest()

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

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
