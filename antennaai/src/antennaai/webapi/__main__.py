# -*- coding: utf-8 -*-
"""``python -m antennaai.webapi`` — run the backend under uvicorn.

    python -m antennaai.webapi [--host 127.0.0.1] [--port 8738]

The port is ordinary (not fixed) so a future launcher can pick a free
one; ``make webdev`` pins 8738 for the dev server's proxy.
"""

from __future__ import annotations

import argparse

import uvicorn


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8738)
    args = ap.parse_args()
    uvicorn.run("antennaai.webapi.app:app", host=args.host, port=args.port,
                log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
