"""Deploy ShopLite: secrets, Argo CD Application, then the load generator.

Usage: python -m scripts.app
Run `make bootstrap` and `python -m scripts.images` first (`make app-up` does the latter).
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from scripts.app_secrets import ensure_secrets
from scripts.kube_guard import ForbiddenContextError, kubectl

ROOT = Path(__file__).resolve().parent.parent
APPLICATION = ROOT / "gitops-template" / "argocd" / "shoplite-local.yaml"
LOADGEN = ROOT / "shoplite" / "loadgen"

WORKLOADS = (
    ("shop", "statefulset/postgres"),
    ("shop", "statefulset/redis"),
    ("external", "deployment/fake-provider"),
    ("shop", "deployment/inventory"),
    ("shop", "deployment/payments"),
    ("shop", "deployment/orders"),
    ("shop", "deployment/gateway"),
)


def wait_until_exists(namespace: str, resource: str, timeout_s: int = 300) -> None:
    deadline = time.monotonic() + timeout_s
    while kubectl("get", resource, "-n", namespace, check=False, capture_output=True).returncode:
        if time.monotonic() > deadline:
            raise SystemExit(f"{resource} was not created; check `kubectl -n argocd get app`")
        time.sleep(3)


def wait_for_app() -> None:
    for namespace, resource in WORKLOADS:
        wait_until_exists(namespace, resource)
        kubectl("rollout", "status", resource, "-n", namespace, "--timeout=300s")


def start_load() -> None:
    files = [f"--from-file={path}" for path in sorted(LOADGEN.glob("*.js"))]
    rendered = kubectl(
        "create", "configmap", "k6-scripts", "-n", "chaos", *files,
        "--dry-run=client", "-o", "yaml",
        capture_output=True,
    ).stdout  # fmt: skip
    kubectl("apply", "-f", "-", input=rendered)
    kubectl("apply", "-f", str(LOADGEN / "k8s.yaml"))
    # k6 reads its scripts only at startup.
    kubectl("rollout", "restart", "deployment/k6-steady", "-n", "chaos")
    kubectl("rollout", "status", "deployment/k6-steady", "-n", "chaos", "--timeout=180s")


def main() -> int:
    try:
        ensure_secrets()
        kubectl("apply", "-f", str(APPLICATION))
        wait_for_app()
        start_load()
    except ForbiddenContextError as exc:
        print(exc, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        return exc.returncode or 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
