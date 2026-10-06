# -*- coding: utf-8 -*-
"""Hash-on-tie: the one honest answer to Windows' filesystem clock.

Windows samples the filesystem clock. Measured 2026-09-09 on this
machine (``workspace/_mtime_probe.py``): 400 sequential same-size
writes produced only **23 distinct ``st_mtime_ns`` values**, and 98
consecutive writes shared one stamp; the sample step ran ~2-16 ms
(Windows' timer granularity, 15.6 ms on most hardware). So the stamp
pair this codebase everywhere treats as identity — ``(mtime, size)`` —
ALIASES a same-size rewrite that lands in the same clock sample as the
previous write, and same-size rewrites are ordinary schematic editing
(R10 -> R11, a value 10k -> 22k). Two proven instances before this
helper existed: ``EditSession._pages_cache`` served a page roster from
before both of two edits, and preview pruning deleted a KEPT page /
spared a GONE one on the same alias.

The rule this module encodes:

* A stamp DIFFERENT from the cached stamp is proof of change (a later
  sample necessarily has a later mtime). Trust it — no reading.
* A stamp EQUAL to the cached stamp is ambiguous only while the cache
  is young: a rewrite that aliases must have happened within one
  sample of the file's own last write. Once the cache was anchored
  (or re-anchored) at least ``CLOCK_GRANULARITY_NS`` after the file's
  mtime, NO later rewrite can alias, and stamp equality is proof of
  unchanged — the fast path the measured speed work depends on
  survives, because the hash fires only for files written within the
  last ~20 ms.
* In the ambiguous window, verify by CONTENT: hash the current bytes
  and compare with the hash recorded when the cache was made. Bytes
  do not alias.

Every consumer must record, alongside its cached stamp, the content
digest and the time it anchored (``cached_at``); ``anchor`` refreshes
that timestamp after a verified tie so the window closes and the fast
path resumes.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

#: Windows samples the filesystem clock. Measured on this machine
#: 2026-09-09: 400 same-size writes -> 23 distinct st_mtime_ns values,
#: 98 consecutive writes on one stamp, sample step ~2.2-15.7 ms
#: (docs/STATUS.md). 20 ms is the measured worst case plus margin.
CLOCK_GRANULARITY_NS = 20_000_000


@dataclass
class Stamp:
    """What a cache must store to make its stamp honest.

    ``mtime_ns``/``size`` are the fast identity; ``digest`` is the
    tie-break (sha256 hex of the bytes, or ``None`` when the file was
    unreadable); ``checked_at_ns`` is when THIS record was last proven
    against the file — the anchor the proof window is measured from.
    """

    mtime_ns: int
    size: int
    digest: str | None
    checked_at_ns: int


def digest_of(path: str | Path) -> str | None:
    """SHA-256 hex of the file's bytes, ``None`` if unreadable."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def anchor_now() -> int:
    return time.time_ns()


def unchanged(path: str | Path, cached: Stamp) -> bool:
    """Has *path* the same content the cached :class:`Stamp` was made
    from?

    Fast path: a different ``(mtime, size)`` is change, proved without
    reading. Equal stamps are trusted only once the cache has been
    anchored at least one clock sample after the file's own mtime —
    before that, a same-size rewrite could have aliased, so the tie is
    broken by hashing the current bytes; on a match the anchor moves
    forward (mutating ``cached.checked_at_ns``), which is what closes
    the window and lets every later check take the fast path again.
    Unreadable files are "changed" — callers re-read and fail honestly.
    """
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return False
    if st.st_size != cached.size or st.st_mtime_ns != cached.mtime_ns:
        return False
    now = time.time_ns()
    if cached.checked_at_ns - cached.mtime_ns >= CLOCK_GRANULARITY_NS:
        return True  # anchored past the alias window: the stamp is proof
    # Ambiguous: a same-size rewrite could have aliased this stamp.
    if cached.digest is None:
        return False
    current = digest_of(p)
    if current is None or current != cached.digest:
        return False
    cached.checked_at_ns = now  # re-anchor: the window closes from here
    return True
