"""Context check used by every script that runs kubectl, Helm or chaos (plan.md §15.3).

Scripts must call `kubectl()` / `helm()` from here instead of invoking the binaries
directly. The context is verified once per call and then pinned on the command line,
so switching the current context mid-script cannot redirect a command elsewhere.

CLI: `python -m scripts.kube_guard` prints the context if allowed, else exits 1.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

DEFAULT_ALLOWED = ("k3d-aisre", "aks-aisre")
ENV_VAR = "ALLOWED_KUBE_CONTEXTS"
DOTENV = Path(__file__).resolve().parent.parent / ".env"

# Flags that would point a command somewhere other than the verified context.
_KUBECTL_TARGET_FLAGS = ("--context", "--cluster", "--kubeconfig", "--server", "-s", "--user")
_HELM_TARGET_FLAGS = ("--kube-context", "--kubeconfig", "--kube-apiserver", "--kube-token")


class ForbiddenContextError(RuntimeError):
    """Raised when a command would touch a cluster that is not on the allow list."""


def _read_dotenv_value(path: Path, key: str) -> str | None:
    if not path.is_file():
        return None
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = raw.strip().partition("=")
        if sep and name.strip() == key:
            return value.strip().strip("\"'")
    return None


def allowed_contexts(env: Mapping[str, str] | None = None, dotenv: Path = DOTENV) -> frozenset[str]:
    """Allow list from the environment, then .env, then the default.

    A variable that is set but empty allows nothing (fail closed).
    """
    environ = os.environ if env is None else env
    raw = environ.get(ENV_VAR)
    if raw is None:
        raw = _read_dotenv_value(dotenv, ENV_VAR)
    if raw is None:
        return frozenset(DEFAULT_ALLOWED)
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def current_context() -> str:
    try:
        result = subprocess.run(
            ["kubectl", "config", "current-context"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ForbiddenContextError("kubectl not found; cannot verify the context") from exc
    except subprocess.TimeoutExpired as exc:
        raise ForbiddenContextError("timed out reading the current context") from exc
    name = result.stdout.strip()
    if result.returncode != 0 or not name:
        raise ForbiddenContextError(f"no current kube context: {result.stderr.strip()}")
    return name


def require_allowed_context() -> str:
    """Return the current context, or raise if it is not allowed."""
    context = current_context()
    allowed = allowed_contexts()
    if context not in allowed:
        raise ForbiddenContextError(
            f"refusing to run: kube context '{context}' is not in {ENV_VAR} "
            f"({', '.join(sorted(allowed)) or 'empty'})"
        )
    return context


def _reject_target_flags(args: Sequence[str], flags: Sequence[str]) -> None:
    for arg in args:
        if arg == "--":
            return
        for flag in flags:
            # Long flags: `--x` or `--x=v`. Short flags may be glued: `-sURL`.
            glued_short = not flag.startswith("--") and arg.startswith(flag)
            if arg == flag or arg.startswith(f"{flag}=") or glued_short:
                raise ForbiddenContextError(f"flag '{flag}' is not allowed; the context is pinned")


def kubectl(*args: str, **run_kwargs: Any) -> subprocess.CompletedProcess[str]:
    _reject_target_flags(args, _KUBECTL_TARGET_FLAGS)
    context = require_allowed_context()
    run_kwargs.setdefault("check", True)
    return subprocess.run(["kubectl", "--context", context, *args], text=True, **run_kwargs)


def helm(*args: str, **run_kwargs: Any) -> subprocess.CompletedProcess[str]:
    """Helm against the cluster. For offline commands such as `helm lint`, call helm directly."""
    _reject_target_flags(args, _HELM_TARGET_FLAGS)
    context = require_allowed_context()
    run_kwargs.setdefault("check", True)
    return subprocess.run(["helm", "--kube-context", context, *args], text=True, **run_kwargs)


def main() -> int:
    try:
        print(require_allowed_context())
    except ForbiddenContextError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
