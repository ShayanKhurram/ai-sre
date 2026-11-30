"""Install cluster add-ons. Phase 1 installs Argo CD.

Usage: python -m scripts.bootstrap
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts.kube_guard import ForbiddenContextError, helm

ROOT = Path(__file__).resolve().parent.parent
ARGOCD_CHART_VERSION = "10.20.0"


def install_argocd() -> None:
    helm(
        "upgrade", "--install", "argocd", "argo-cd",
        "--repo", "https://argoproj.github.io/argo-helm",
        "--version", ARGOCD_CHART_VERSION,
        "--namespace", "argocd", "--create-namespace",
        "--values", str(ROOT / "platform" / "argocd" / "values.yaml"),
        "--wait", "--timeout", "10m",
    )  # fmt: skip


def main() -> int:
    try:
        install_argocd()
    except ForbiddenContextError as exc:
        print(exc, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        return exc.returncode or 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
