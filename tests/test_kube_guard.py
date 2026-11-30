"""The context check must block any cluster that is not on the allow list.

These tests use the real kubectl binary against a throwaway kubeconfig, so they never
read or change the user's own kubeconfig and never contact a cluster.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import kube_guard
from scripts.kube_guard import ForbiddenContextError

ROOT = Path(__file__).resolve().parent.parent

needs_kubectl = pytest.mark.skipif(shutil.which("kubectl") is None, reason="kubectl not installed")


def write_kubeconfig(path: Path, context: str) -> Path:
    path.write_text(
        f"""apiVersion: v1
kind: Config
current-context: "{context}"
clusters:
  - name: fake
    cluster:
      server: https://127.0.0.1:1
users:
  - name: fake
    user: {{}}
contexts:
  - name: "{context or "unused"}"
    context:
      cluster: fake
      user: fake
""",
        encoding="utf-8",
    )
    return path


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(kube_guard.ENV_VAR, raising=False)
    monkeypatch.setattr(kube_guard, "DOTENV", tmp_path / "missing.env")
    monkeypatch.setenv("KUBECONFIG", str(tmp_path / "missing-kubeconfig"))


def use_context(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, context: str) -> None:
    config = write_kubeconfig(tmp_path / "kubeconfig", context)
    monkeypatch.setenv("KUBECONFIG", str(config))


@needs_kubectl
@pytest.mark.parametrize("context", ["fake-production", "k3d-aisre-prod", "k3d-other", "K3D-AISRE"])
def test_blocks_fake_context(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, context: str) -> None:
    use_context(monkeypatch, tmp_path, context)
    with pytest.raises(ForbiddenContextError, match="refusing to run"):
        kube_guard.require_allowed_context()


@needs_kubectl
@pytest.mark.parametrize("context", ["k3d-aisre", "aks-aisre"])
def test_allows_project_contexts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, context: str
) -> None:
    use_context(monkeypatch, tmp_path, context)
    assert kube_guard.require_allowed_context() == context


@needs_kubectl
def test_blocks_when_there_is_no_current_context() -> None:
    with pytest.raises(ForbiddenContextError, match="no current kube context"):
        kube_guard.require_allowed_context()


@needs_kubectl
def test_cli_exits_nonzero_on_fake_context(tmp_path: Path) -> None:
    config = write_kubeconfig(tmp_path / "kubeconfig", "fake-production")
    import os

    env = {**os.environ, "KUBECONFIG": str(config), kube_guard.ENV_VAR: "k3d-aisre,aks-aisre"}
    result = subprocess.run(
        [sys.executable, "-m", "scripts.kube_guard"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "fake-production" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("wrapper", [kube_guard.kubectl, kube_guard.helm])
def test_wrappers_run_nothing_on_fake_context(
    monkeypatch: pytest.MonkeyPatch, wrapper: object
) -> None:
    def forbidden_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a command ran against a forbidden context")

    monkeypatch.setattr(kube_guard, "current_context", lambda: "fake-production")
    monkeypatch.setattr("subprocess.run", forbidden_run)
    assert callable(wrapper)
    with pytest.raises(ForbiddenContextError):
        wrapper("version")


@pytest.mark.parametrize(
    ("wrapper", "binary", "flag"),
    [
        (kube_guard.kubectl, "kubectl", "--context"),
        (kube_guard.helm, "helm", "--kube-context"),
    ],
)
def test_wrappers_pin_the_verified_context(
    monkeypatch: pytest.MonkeyPatch, wrapper: object, binary: str, flag: str
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(kube_guard, "current_context", lambda: "k3d-aisre")
    monkeypatch.setattr("subprocess.run", lambda cmd, **kw: calls.append(cmd))
    assert callable(wrapper)
    wrapper("version")
    assert calls == [[binary, flag, "k3d-aisre", "version"]]


@pytest.mark.parametrize(
    "args",
    [
        ("get", "pods", "--context", "prod"),
        ("get", "pods", "--context=prod"),
        ("get", "pods", "--cluster=prod"),
        ("get", "pods", "--kubeconfig", "other"),
        ("get", "pods", "--server=https://prod"),
        ("get", "pods", "-shttps://prod"),
    ],
)
def test_kubectl_rejects_flags_that_retarget(args: tuple[str, ...]) -> None:
    with pytest.raises(ForbiddenContextError, match="not allowed"):
        kube_guard.kubectl(*args)


@pytest.mark.parametrize("arg", ["--kube-context=prod", "--kubeconfig=x", "--kube-apiserver=x"])
def test_helm_rejects_flags_that_retarget(arg: str) -> None:
    with pytest.raises(ForbiddenContextError, match="not allowed"):
        kube_guard.helm("list", arg)


def test_default_allow_list(tmp_path: Path) -> None:
    assert kube_guard.allowed_contexts({}, tmp_path / "none") == {"k3d-aisre", "aks-aisre"}


def test_empty_allow_list_allows_nothing(tmp_path: Path) -> None:
    assert kube_guard.allowed_contexts({kube_guard.ENV_VAR: ""}, tmp_path / "none") == frozenset()


def test_environment_overrides_dotenv(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("ALLOWED_KUBE_CONTEXTS=from-dotenv\n", encoding="utf-8")
    assert kube_guard.allowed_contexts({}, dotenv) == {"from-dotenv"}
    assert kube_guard.allowed_contexts({kube_guard.ENV_VAR: " a , b "}, dotenv) == {"a", "b"}
