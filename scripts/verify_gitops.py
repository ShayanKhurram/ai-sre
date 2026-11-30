"""Check that a commit to the GitOps repo is deployed by Argo CD within 2 minutes.

Pushes a payments release (1.0.0 -> 1.0.1), times the rollout, then reverts it and times
that too. Nothing in the cluster is changed directly.

Usage: python -m scripts.verify_gitops OWNER/NAME
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from scripts.kube_guard import ForbiddenContextError, kubectl, require_allowed_context

LIMIT_S = 120
VALUES = "apps/shoplite/values.yaml"


def set_tag(text: str, service: str, tag: str) -> str:
    """Change one service's image tag and nothing else, keeping the diff to one line."""
    pattern = rf'(^  {re.escape(service)}:\n(?:    .*\n)*?      tag: )"[^"\n]*"'
    updated, count = re.subn(pattern, rf'\g<1>"{tag}"', text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"no image tag found for service '{service}'")
    return updated


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True)


def deployed(tag: str) -> bool:
    raw = kubectl("get", "deployment", "payments", "-n", "shop", "-o", "json", capture_output=True)
    deployment = json.loads(raw.stdout)
    image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
    status = deployment.get("status", {})
    wanted = deployment["spec"]["replicas"]
    return (
        image.endswith(f":{tag}")
        and status.get("observedGeneration") == deployment["metadata"]["generation"]
        and status.get("updatedReplicas") == wanted
        and status.get("availableReplicas") == wanted
        and status.get("replicas") == wanted
    )


def push_and_time(repo: Path, tag: str) -> float:
    git(repo, "push", "-q", "origin", "main")
    started = time.monotonic()
    while not deployed(tag):
        if time.monotonic() - started > LIMIT_S * 2:
            raise SystemExit(f"payments:{tag} was not deployed after {LIMIT_S * 2}s")
        time.sleep(3)
    elapsed = time.monotonic() - started
    print(f"payments:{tag} rolled out {elapsed:.0f}s after the push", flush=True)
    return elapsed


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m scripts.verify_gitops OWNER/NAME", file=sys.stderr)
        return 2
    try:
        require_allowed_context()
        if not deployed("1.0.0"):
            raise SystemExit("expected payments:1.0.0 to be running before the check")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "gitops"
            subprocess.run(
                ["git", "clone", "-q", f"https://github.com/{argv[0]}.git", str(repo)], check=True
            )
            values = repo / VALUES
            text = values.read_text(encoding="utf-8")
            values.write_text(set_tag(text, "payments", "1.0.1"), encoding="utf-8", newline="\n")
            git(repo, "commit", "-q", "-am", "payments: release 1.0.1")
            forward = push_and_time(repo, "1.0.1")
            git(repo, "revert", "--no-edit", "HEAD")
            back = push_and_time(repo, "1.0.0")
    except ForbiddenContextError as exc:
        print(exc, file=sys.stderr)
        return 1
    if max(forward, back) > LIMIT_S:
        print(f"FAIL: slower than {LIMIT_S}s", file=sys.stderr)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
