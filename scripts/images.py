"""Build the ShopLite images and push them to the local registry.

Usage: python -m scripts.images
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CONTEXT = Path(__file__).resolve().parent.parent / "shoplite"
PUSH_REGISTRY = "127.0.0.1:5001/shoplite"
SERVICES = ("gateway", "orders", "inventory", "payments", "fake-provider")


@dataclass(frozen=True)
class Image:
    service: str
    tag: str
    target: str = "release"

    @property
    def reference(self) -> str:
        return f"{PUSH_REGISTRY}/{self.service}:{self.tag}"


def catalogue() -> list[Image]:
    images = [Image(service, "1.0.0") for service in SERVICES if service != "gateway"]
    images.append(Image("gateway", "1.0.1"))
    # A second good release, used to check that a deploy through git works.
    images.append(Image("payments", "1.0.1"))
    # Defective releases for incident drills. They get ordinary version numbers: a
    # telltale tag would show up in the commit diff and give the root cause away.
    images += [Image("orders", "1.1.0", "faulty"), Image("inventory", "1.1.0", "faulty")]
    return images


def build_command(image: Image) -> list[str]:
    return [
        "docker",
        "build",
        "--quiet",
        # Plain single-platform images that the k3d registry accepts.
        "--provenance=false",
        "--target",
        image.target,
        "--build-arg",
        f"SERVICE={image.service.replace('-', '_')}",
        "--build-arg",
        f"VERSION={image.tag}",
        "--tag",
        image.reference,
        str(CONTEXT),
    ]


def main() -> int:
    for image in catalogue():
        print(f"building {image.service}:{image.tag}", flush=True)
        try:
            subprocess.run(build_command(image), check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["docker", "push", "--quiet", image.reference], check=True)
        except subprocess.CalledProcessError as exc:
            print(f"failed: {' '.join(exc.cmd)}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
