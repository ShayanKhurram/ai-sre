"""Create the namespaces and ShopLite secrets. Secrets are generated, never stored in git.

Existing secrets are left alone. Values are passed to kubectl on stdin and never printed.
"""

from __future__ import annotations

import base64
import json
import secrets
import sys
from typing import Any

from scripts.kube_guard import ForbiddenContextError, kubectl

NAMESPACES = ("shop", "external", "chaos")


def ensure_namespace(name: str) -> None:
    exists = kubectl("get", "namespace", name, check=False, capture_output=True)
    if exists.returncode != 0:
        kubectl("create", "namespace", name)


def read_secret(namespace: str, name: str, key: str) -> str | None:
    result = kubectl(
        "get",
        "secret",
        name,
        "-n",
        namespace,
        "--ignore-not-found",
        "-o",
        "json",
        capture_output=True,
    )
    if not result.stdout.strip():
        return None
    return base64.b64decode(json.loads(result.stdout)["data"][key]).decode()


def create_secret(namespace: str, name: str, key: str, value: str) -> None:
    manifest: dict[str, Any] = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name, "namespace": namespace},
        "type": "Opaque",
        "stringData": {key: value},
    }
    # `create`, not `apply`: apply would copy the value into an annotation.
    kubectl("create", "-f", "-", input=json.dumps(manifest))


def ensure_secrets() -> None:
    for namespace in NAMESPACES:
        ensure_namespace(namespace)
    if read_secret("shop", "postgres-credentials", "password") is None:
        create_secret("shop", "postgres-credentials", "password", secrets.token_urlsafe(24))
    # The caller and the provider must hold the same API key.
    holders = (("shop", "payments-secrets"), ("external", "fake-provider-secrets"))
    existing = {h: read_secret(*h, "provider-api-key") for h in holders}
    api_key = next((v for v in existing.values() if v), None) or secrets.token_urlsafe(24)
    for holder, value in existing.items():
        if value is None:
            create_secret(*holder, "provider-api-key", api_key)
        elif value != api_key:
            raise SystemExit("provider API keys differ between namespaces; delete both secrets")


def main() -> int:
    try:
        ensure_secrets()
    except ForbiddenContextError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("namespaces and secrets are in place")
    return 0


if __name__ == "__main__":
    sys.exit(main())
