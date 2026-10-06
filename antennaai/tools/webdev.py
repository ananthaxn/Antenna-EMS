# -*- coding: utf-8 -*-
"""Start Antenna Studio's web app: ``python tools/webdev.py`` (or ``make webdev``).

The web app is LibreChat's own client (``web/``) served by Antenna
Studio's backend (``antennaai.webapi``) on ONE port:

1. the first time, it installs the web app's packages (``npm ci`` in
   ``web/``, a few minutes) and builds it (``npm run build``, about two
   minutes); after that it rebuilds only when a file under ``web/``
   changed;
2. it starts the backend on 127.0.0.1:8738 (``--port`` to change it);
3. it opens the page in your browser, and stops the server on Ctrl+C.

``--dev`` is for working on the web app itself: LibreChat's Vite dev
server runs on ``--web-port`` (3091) with live reload and sends API calls
to the backend.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
DIST_INDEX = WEB_DIR / "client" / "dist" / "index.html"
#: what a build is made from; a change in any of these means rebuild
SOURCES = [WEB_DIR / "client" / "src", WEB_DIR / "client" / "index.html",
           WEB_DIR / "client" / "vite.config.ts", WEB_DIR / "packages" / "client" / "src",
           WEB_DIR / "packages" / "data-provider" / "src"]
SHELL = sys.platform == "win32"


def say(text: str) -> None:
    print(f"  {text}", flush=True)


def wait_for(port: int, path: str = "/health", timeout: float = 60) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            conn.request("GET", path)
            conn.getresponse()
            conn.close()
            return True
        except OSError:
            time.sleep(0.5)
    return False


def newest_source() -> float:
    newest = 0.0
    for source in SOURCES:
        if source.is_file():
            newest = max(newest, source.stat().st_mtime)
        elif source.is_dir():
            for path in source.rglob("*"):
                if path.is_file():
                    newest = max(newest, path.stat().st_mtime)
    return newest


def npm(*args: str) -> int:
    return subprocess.call(["npm", *args], cwd=WEB_DIR, shell=SHELL)


def ensure_built(force: bool) -> bool:
    if shutil.which("npm") is None:
        if DIST_INDEX.is_file():
            say("npm was not found, so the web app cannot be rebuilt; using the last build.")
            return True
        print("\n  Node.js is needed to build the web app the first time.\n"
              "  Install it from https://nodejs.org (the LTS version), reopen this\n"
              "  window, and run this again.", file=sys.stderr)
        return False
    # the packages are (re)installed whenever package-lock.json changed
    # since the last install: an older version's node_modules (the v0.4
    # page had its own) would otherwise make the build fail
    lock = hashlib.sha1((WEB_DIR / "package-lock.json").read_bytes()).hexdigest()
    stamp = WEB_DIR / "node_modules" / ".antennaai-installed"
    installed = stamp.read_text(encoding="utf-8").strip() if stamp.is_file() else ""
    if installed != lock:
        say("Installing the web app's packages (first time only, a few minutes)...")
        if npm("ci", "--no-audit", "--no-fund") != 0:
            print("  npm ci failed; see the messages above.", file=sys.stderr)
            return False
        stamp.write_text(lock, encoding="utf-8")
        force = True
    stale = not DIST_INDEX.is_file() or newest_source() > DIST_INDEX.stat().st_mtime
    if force or stale:
        say("Building the web app (about two minutes)...")
        if npm("run", "build") != 0:
            print("  The build failed; see the messages above.", file=sys.stderr)
            return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", "--backend-port", dest="port", type=int, default=8738,
                    help="the server's port (default 8738)")
    ap.add_argument("--dev", action="store_true",
                    help="also run the Vite dev server with live reload (for web app work)")
    ap.add_argument("--web-port", type=int, default=3091,
                    help="the Vite dev server's port with --dev (default 3091)")
    ap.add_argument("--rebuild", action="store_true", help="build the web app even if unchanged")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = ap.parse_args()

    print("\n  Antenna Studio\n")
    if not args.dev and not ensure_built(args.rebuild):
        return 1

    backend = subprocess.Popen([sys.executable, "-m", "antennaai.webapi", "--port", str(args.port)],
                               cwd=ROOT)
    children = [backend]
    try:
        if not wait_for(args.port):
            print(f"  The server did not start on port {args.port}.", file=sys.stderr)
            return 1
        url = f"http://127.0.0.1:{args.port}/"
        if args.dev:
            # 127.0.0.1, not localhost: on Windows localhost can resolve to IPv6 only
            env = {**os.environ, "BACKEND_PORT": str(args.port), "PORT": str(args.web_port),
                   "HOST": "127.0.0.1"}
            children.append(subprocess.Popen(["npm", "run", "dev"], cwd=WEB_DIR, env=env,
                                             shell=SHELL))
            url = f"http://127.0.0.1:{args.web_port}/"
            if not wait_for(args.web_port, "/", timeout=120):
                print("  The dev server did not start; see the messages above.", file=sys.stderr)
                return 1
        print(f"\n  Open {url}\n  Stop with Ctrl+C.\n", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()


if __name__ == "__main__":
    raise SystemExit(main())
