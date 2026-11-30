"""Placeholder for Makefile targets that a later phase implements."""

from __future__ import annotations

import sys


def main(argv: list[str]) -> int:
    target, phase = argv
    print(f"'make {target}' is not implemented yet (plan.md Phase {phase})", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
