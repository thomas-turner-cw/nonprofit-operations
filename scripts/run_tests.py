#!/usr/bin/env python3
"""Run every skill's test suite, one process per suite.

Each skill keeps its tests in a local `tests/` package and imports its own module by
name, so the suites cannot share one pytest session.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    suites = sorted(p.parent for p in ROOT.glob("plugins/*/skills/*/tests"))
    failed = []
    for suite in suites:
        print(f"== {suite.relative_to(ROOT)}", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=suite)
        if result.returncode != 0:
            failed.append(suite.relative_to(ROOT))
    print(f"\n{len(suites) - len(failed)} of {len(suites)} suites passed")
    for suite in failed:
        print(f"FAILED {suite}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
