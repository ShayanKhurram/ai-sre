"""The GitOps repo is public and the agent reads it, so check what goes into it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts.images import SERVICES, catalogue
from scripts.verify_gitops import set_tag

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "gitops-template"
FILES = sorted(p for p in TEMPLATE.rglob("*") if p.is_file() and p.name != ".gitkeep")
VALUES = (TEMPLATE / "apps" / "shoplite" / "values.yaml").read_text(encoding="utf-8")

# Words that would tell the agent an incident was staged.
GIVEAWAYS = re.compile(
    r"\b(chaos|faulty|buggy|bug|inject\w*|drill|scenarios?|ground.truth|incident)\b",
    re.IGNORECASE,
)


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(TEMPLATE)))
def test_template_does_not_hint_at_staged_incidents(path: Path) -> None:
    assert not GIVEAWAYS.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(TEMPLATE)))
def test_template_holds_no_secrets(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "kind: Secret" not in text
    assert not re.search(r"(?i)(password|api[_-]?key|token):\s*[\"']?[A-Za-z0-9+/_-]{12,}$", text,
                         re.MULTILINE)  # fmt: skip


def test_no_release_tag_names_the_defect() -> None:
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", image.tag) for image in catalogue())


@pytest.mark.parametrize("service", SERVICES)
def test_every_deployed_tag_is_built_as_a_release(service: str) -> None:
    block = re.search(rf'^  {service}:\n(?:    .*\n)*?      tag: "([^"]+)"', VALUES, re.MULTILINE)
    assert block
    built = {(i.service, i.tag) for i in catalogue() if i.target == "release"}
    assert (service, block.group(1)) in built


def test_set_tag_changes_only_the_named_service() -> None:
    updated = set_tag(VALUES, "payments", "9.9.9")
    before, after = VALUES.splitlines(), updated.splitlines()
    changed = [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert len(changed) == 1 and after[changed[0]].strip() == 'tag: "9.9.9"'
    assert after.index("  payments:") < changed[0] < after.index("  fake-provider:")
    with pytest.raises(ValueError):
        set_tag(VALUES, "missing", "1.0.0")


def test_app_pods_disable_service_links() -> None:
    # A Service named "redis" would otherwise set REDIS_PORT=tcp://10.x.x.x:6379.
    template = (TEMPLATE / "apps" / "shoplite" / "templates" / "services.yaml").read_text(
        encoding="utf-8"
    )
    assert "enableServiceLinks: false" in template
