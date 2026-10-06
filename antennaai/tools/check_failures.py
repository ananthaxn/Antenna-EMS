"""Compare the pytest failure SET against tests/known_failures.txt.

Exit 0 only when the sets are exactly equal:
- a failure that is not listed fails the run (new regression);
- a listed test that now passes also fails the run - the list may only
  get smaller, so delist the test in the same commit that fixes it.

Usage: python tools/check_failures.py <pytest.log> <known_failures.txt>
"""
from __future__ import annotations

import re
import sys
from pathlib import Path


def failures_from_log(path: str) -> set[str]:
    ids: set[str] = set()
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        m = re.match(r"^(FAILED|ERROR)\s+(\S+)", line.strip())
        if m:
            ids.add(m.group(2))
    return ids


def known_from_list(path: str) -> set[str]:
    p = Path(path)
    if not p.exists():
        sys.exit(f"known-failures list missing: {path}")
    out: set[str] = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.add(line)
    return out


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    got = failures_from_log(sys.argv[1])
    known = known_from_list(sys.argv[2])

    new = got - known
    fixed = known - got
    for t in sorted(new):
        print(f"NEW FAILURE: {t}")
    for t in sorted(fixed):
        print(f"LISTED BUT PASSING (delist it in this commit): {t}")
    if new or fixed:
        sys.exit(1)
    print(f"baseline exact: {len(known)} known failures, none new, none passing")


if __name__ == "__main__":
    main()
