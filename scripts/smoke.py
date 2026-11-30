"""Complete a checkout through the gateway with curl, over a temporary port-forward.

Usage: python -m scripts.smoke
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import uuid
from typing import Any

from scripts.kube_guard import ForbiddenContextError, require_allowed_context


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def curl(method: str, url: str, body: dict[str, Any] | None = None) -> tuple[int, str]:
    cmd = ["curl", "-s", "--max-time", "20", "-X", method, "-w", "\n%{http_code}", url]
    if body is not None:
        cmd += ["-H", "content-type: application/json", "-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, check=False).stdout
    text, _, code = out.rpartition("\n")
    return int(code or 0), text


def step(method: str, url: str, expected: int, body: dict[str, Any] | None = None) -> Any:
    status, text = curl(method, url, body)
    path = url.split("/", 3)[3]
    shown = text if len(text) < 160 else text[:157] + "..."
    print(f"{method:4} /{path} -> {status} {shown}")
    if status != expected:
        raise SystemExit(f"expected HTTP {expected}")
    return json.loads(text)


def wait_for_gateway(base: str, forward: subprocess.Popen[bytes]) -> None:
    for _ in range(40):
        if forward.poll() is not None:
            raise SystemExit("port-forward exited")
        if curl("GET", f"{base}/healthz")[0] == 200:
            return
        time.sleep(0.5)
    raise SystemExit("gateway did not answer through the port-forward")


def checkout(base: str) -> None:
    cart = f"smoke-{uuid.uuid4().hex[:8]}"
    step("GET", f"{base}/api/products/SKU-001", 200)
    step("POST", f"{base}/api/cart/{cart}/items", 201, {"sku": "SKU-001", "quantity": 2})
    order = step("POST", f"{base}/api/checkout", 201, {"cart_id": cart})
    saved = step("GET", f"{base}/api/orders/{order['order_id']}", 200)
    if saved["status"] != "paid":
        raise SystemExit(f"order is {saved['status']}, not paid")
    print("checkout completed")


def main() -> int:
    try:
        context = require_allowed_context()
    except ForbiddenContextError as exc:
        print(exc, file=sys.stderr)
        return 1
    port = free_port()
    forward = subprocess.Popen(
        ["kubectl", "--context", context, "-n", "shop", "port-forward",
         "--address", "127.0.0.1", "svc/gateway", f"{port}:8000"],
        stdout=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        base = f"http://127.0.0.1:{port}"
        wait_for_gateway(base, forward)
        checkout(base)
    finally:
        forward.terminate()
        forward.wait(timeout=10)
    return 0


if __name__ == "__main__":
    sys.exit(main())
