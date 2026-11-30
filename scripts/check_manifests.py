"""Render the ShopLite chart for every overlay and validate it with kubeconform. Offline.

Uses a local kubeconform if there is one, otherwise the official container image.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHART = ROOT / "gitops-template" / "apps" / "shoplite"
EXTRA = (ROOT / "shoplite" / "loadgen" / "k8s.yaml",)
KUBERNETES_VERSION = "1.35.0"
IMAGE = "ghcr.io/yannh/kubeconform:v0.8.0"


def render(overlay: str) -> str:
    return subprocess.run(
        ["helm", "template", "shoplite", str(CHART),
         "-f", str(CHART / "values.yaml"), "-f", str(CHART / f"values-{overlay}.yaml")],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip


def kubeconform(manifests: str) -> int:
    binary = shutil.which("kubeconform")
    base = [binary] if binary else ["docker", "run", "--rm", "-i", IMAGE]
    cmd = [*base, "-strict", "-summary", "-kubernetes-version", KUBERNETES_VERSION, "-"]
    return subprocess.run(cmd, input=manifests, text=True).returncode


def main() -> int:
    results = []
    for overlay in ("local", "azure"):
        print(f"kubeconform: chart with values-{overlay}.yaml", flush=True)
        results.append(kubeconform(render(overlay)))
    for path in EXTRA:
        print(f"kubeconform: {path.relative_to(ROOT)}", flush=True)
        results.append(kubeconform(path.read_text(encoding="utf-8")))
    return 1 if any(results) else 0


if __name__ == "__main__":
    sys.exit(main())
