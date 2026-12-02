"""Minimal Clash Verge controller client over the Windows named pipe.

Used only to borrow a different egress for the polite ctext corpus fetch; the
previous node is restored when the fetch finishes.
"""

from __future__ import annotations

import json
import subprocess

PIPE = r"\\.\pipe\verge-mihomo-sidecar-release-5641ec6f6579d2516d9c1428c6fafc6eca24c74592742f1b6bcaebe8e6605a7e"
SECRET = "set-your-secret"


def request(method: str, path: str, body: dict | None = None) -> dict:
    payload = json.dumps(body or {}).encode()
    req = (
        f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n"
        f"Authorization: Bearer {SECRET}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n"
    ).encode() + payload
    with open(PIPE, "r+b", buffering=0) as fh:
        fh.write(req)
        chunks = []
        while True:
            b = fh.read(65536)
            if not b:
                break
            chunks.append(b)
    raw = b"".join(chunks)
    head, _, body_bytes = raw.partition(b"\r\n\r\n")
    status = head.split(b"\r\n", 1)[0].decode(errors="replace")
    if "200" not in status and "204" not in status:
        raise RuntimeError(f"{status}: {body_bytes[:200]!r}")
    return json.loads(body_bytes or b"{}")


def groups() -> list[dict]:
    data = request("GET", "/proxies")["proxies"]
    out = []
    for name, p in data.items():
        if p.get("type") in ("Selector", "URLTest", "Fallback", "LoadBalance"):
            out.append({"name": name, "type": p["type"], "now": p.get("now"), "all": p.get("all", [])})
    return out


def switch(group: str, node: str) -> None:
    request("PUT", f"/proxies/{group}", {"name": node})


if __name__ == "__main__":
    for g in groups():
        print(f"[{g['type']}] {g['name']}  now={g['now']}  options={len(g['all'])}")
