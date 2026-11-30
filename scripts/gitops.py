"""Create the GitOps repo from gitops-template/. Only ever seeds an empty repo.

Usage: python -m scripts.gitops init OWNER/NAME
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent.parent / "gitops-template"


def run(*cmd: str, cwd: Path | None = None) -> None:
    subprocess.run(cmd, cwd=cwd, check=True)


def init(repo: str) -> None:
    view = subprocess.run(
        ["gh", "repo", "view", repo, "--json", "isEmpty", "--jq", ".isEmpty"],
        capture_output=True,
        text=True,
    )
    if view.returncode != 0:
        run(
            "gh", "repo", "create", repo, "--public",
            "--description", "Deployment manifests for ShopLite, watched by Argo CD",
        )  # fmt: skip
    elif view.stdout.strip() != "true":
        raise SystemExit(f"{repo} already has commits; refusing to overwrite it")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "gitops"
        shutil.copytree(TEMPLATE, work, ignore=shutil.ignore_patterns(".gitkeep"))
        (work / ".gitattributes").write_text("* text=auto eol=lf\n", newline="\n")
        run("git", "init", "-q", "-b", "main", cwd=work)
        run("git", "add", "-A", cwd=work)
        run("git", "commit", "-q", "-m", "Add ShopLite deployment manifests", cwd=work)
        run("git", "remote", "add", "origin", f"https://github.com/{repo}.git", cwd=work)
        run("git", "push", "-q", "-u", "origin", "main", cwd=work)
    print(f"seeded https://github.com/{repo}")


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "init" or "/" not in argv[1]:
        print("usage: python -m scripts.gitops init OWNER/NAME", file=sys.stderr)
        return 2
    init(argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
