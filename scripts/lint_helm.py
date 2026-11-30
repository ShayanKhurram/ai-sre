"""Run `helm lint` on every chart in the repo. Offline: never touches a cluster."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEARCH = ("gitops-template", "platform", "mcp_servers", "executor", "agent", "infra")


def find_charts() -> list[Path]:
    return sorted(
        chart.parent
        for top in SEARCH
        for chart in (ROOT / top).rglob("Chart.yaml")
        # Vendored subcharts are linted through their parent.
        if "charts" not in chart.parent.relative_to(ROOT).parts[:-1]
    )


def main() -> int:
    charts = find_charts()
    if not charts:
        print("helm lint: no charts yet")
        return 0
    failed = [c for c in charts if subprocess.run(["helm", "lint", str(c)]).returncode != 0]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
