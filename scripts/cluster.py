"""Create or delete the local k3d cluster.

Usage: python -m scripts.cluster up|down
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts.kube_guard import ForbiddenContextError, kubectl

CLUSTER_NAME = "aisre"
CONFIG = Path(__file__).resolve().parent.parent / "k3d" / "aisre.yaml"


def _k3d(*args: str, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["k3d", *args], check=True, text=True, capture_output=capture)


def cluster_exists() -> bool:
    out = _k3d("cluster", "list", "-o", "json", capture=True).stdout
    return any(c["name"] == CLUSTER_NAME for c in json.loads(out or "[]"))


def up() -> None:
    if cluster_exists():
        print(f"cluster '{CLUSTER_NAME}' already exists; starting it")
        _k3d("cluster", "start", CLUSTER_NAME)
        # `cluster start` does not switch context, so merge and switch explicitly.
        _k3d("kubeconfig", "merge", CLUSTER_NAME, "-d", "-s")
    else:
        _k3d("cluster", "create", "--config", str(CONFIG))
    kubectl("wait", "--for=condition=Ready", "nodes", "--all", "--timeout=180s")
    kubectl("get", "nodes")


def down() -> None:
    # k3d targets the cluster by its fixed name and never uses the current context.
    if not cluster_exists():
        print(f"cluster '{CLUSTER_NAME}' does not exist; nothing to delete")
        return
    _k3d("cluster", "delete", CLUSTER_NAME)


def main(argv: list[str]) -> int:
    actions = {"up": up, "down": down}
    if len(argv) != 1 or argv[0] not in actions:
        print("usage: python -m scripts.cluster up|down", file=sys.stderr)
        return 2
    try:
        actions[argv[0]]()
    except ForbiddenContextError as exc:
        print(exc, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"command failed ({exc.returncode}): {' '.join(map(str, exc.cmd))}", file=sys.stderr)
        return exc.returncode or 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
