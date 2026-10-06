# -*- coding: utf-8 -*-
"""Antenna Studio as a desktop app: ``antennaai app`` (the packaged .exe).

It runs the web app's server (``antennaai.webapi``) inside this process and
shows the page in its own window, drawn by Windows' built-in Edge engine
(WebView2) through pywebview. Closing the window stops the server.

* If Antenna Studio is already running on the port WITH a window, a
  second launch opens another window on it. A leftover copy whose window
  is gone is ended first, and this launch starts fresh.
* If the port is taken by something else, a free port is used.
* If the window cannot be created (pywebview or WebView2 missing), the
  page opens in the default browser and the server keeps running until
  the process is stopped.

Nothing here builds the web page: it must already exist (the packaged
app ships it; from source, ``python tools/webdev.py`` builds it).
"""

from __future__ import annotations

import argparse
import os
import http.client
import json
import socket
import sys
import threading
import time
import webbrowser

TITLE = "Antenna Studio"
DEFAULT_PORT = 8738
HOST = "127.0.0.1"


def _health(port: int, timeout: float = 1.0) -> dict | None:
    """Antenna Studio's health answer on ``port``, or None if something
    else (or nothing) is listening there."""
    try:
        conn = http.client.HTTPConnection(HOST, port, timeout=timeout)
        conn.request("GET", "/api/antenna/health")
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        if resp.status != 200:
            return None
        data = json.loads(body or b"{}")
        return data if isinstance(data, dict) and data.get("ok") else None
    except (OSError, ValueError):
        return None


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((HOST, port))
            return True
        except OSError:
            return False


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


class Server:
    """The web app's server on a background thread of this process."""

    def __init__(self, port: int) -> None:
        import uvicorn

        from antennaai.webapi.app import app

        self.port = port
        # log_config=None: a windowed .exe has no console, and uvicorn's
        # default logging config writes to one
        config = uvicorn.Config(app, host=HOST, port=port, log_level="warning",
                                log_config=None, access_log=False)
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, name="antenna-server",
                                        daemon=True)

    def start(self, timeout: float = 60.0) -> bool:
        self._thread.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if _health(self.port) is not None:
                return True
            if not self._thread.is_alive():
                return False
            time.sleep(0.2)
        return False

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)

    def wait(self) -> None:
        while self._thread.is_alive():
            self._thread.join(timeout=0.5)


#: app windows open in THIS process. The health answer carries it, so a
#: new launch can tell a live app from a leftover one with no window.
WINDOWS_OPEN = 0
#: set once a window has been shown: after that, the app never falls
#: back to "open it in the browser and keep running"
_SHOWN = threading.Event()


def _on_closed() -> None:
    """The window is gone: end the process, whatever else is running.

    2026-09-25: after 0.6.5 the app could still stay in the background
    once its window was closed. Waiting for ``webview.start()`` to
    return is not enough -- if it never returns, or raises on the way
    out (which used to fall back to opening a browser and serving
    forever), the process lingers with no window. The close itself now
    ends it, two seconds later at most."""
    global WINDOWS_OPEN
    WINDOWS_OPEN = max(0, WINDOWS_OPEN - 1)
    if WINDOWS_OPEN == 0:
        threading.Timer(2.0, _end_process).start()


def _window(url: str) -> bool:
    """Show ``url`` in an app window until it is closed. False when no
    window could be made (the caller falls back to the browser)."""
    global WINDOWS_OPEN
    try:
        import webview
    except Exception:  # noqa: BLE001 — not installed, or its GUI stack failed
        return False
    from antennaai.paths import data_root

    try:
        # "Export chat" and file downloads are refused by default
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    except Exception:  # noqa: BLE001 — older pywebview: keep its defaults
        pass
    try:
        window = webview.create_window(TITLE, url, width=1440, height=920,
                                       min_size=(900, 600), text_select=True)
        WINDOWS_OPEN += 1
        try:
            window.events.shown += lambda *a: _SHOWN.set()
            window.events.closed += lambda *a: _on_closed()
        except Exception:  # noqa: BLE001 — older pywebview: start() returning still ends it
            _SHOWN.set()
        # not private: the page keeps its settings (theme, open panels)
        # between launches, in the app's own data folder
        storage = data_root() / "webview"
        storage.mkdir(parents=True, exist_ok=True)
        webview.start(private_mode=False, storage_path=str(storage))
        return True
    except Exception:  # noqa: BLE001 — e.g. WebView2 runtime missing
        # a window that was on screen and failed on the way out is still
        # a closed app, not a reason to start serving a browser
        return _SHOWN.is_set()


def quit_leftover(port: int, wait: float = 10.0) -> bool:
    """Ask an Antenna Studio that has NO window left to end itself.

    A leftover app (window closed, process still running) holds its
    files -- a rebuild fails -- and a new launch used to join it and show
    whatever old version it was. Only an app reporting zero windows is
    asked; a web-mode server (``antenna-web``) or an app with a window
    open is left alone. True when the port is free afterwards."""
    info = _health(port)
    if info is None:
        return _port_free(port)
    if info.get("mode") != "desktop" or info.get("windows", 1) != 0:
        return False
    try:
        conn = http.client.HTTPConnection(HOST, port, timeout=2)
        conn.request("POST", "/api/antenna/quit")
        conn.getresponse().read()
        conn.close()
    except OSError:
        pass
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if _health(port, timeout=0.5) is None and _port_free(port):
            return True
        time.sleep(0.25)
    return False


def app_status() -> dict:
    """What the health answer says about this process."""
    return {"mode": "desktop", "windows": WINDOWS_OPEN, "pid": os.getpid()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="antennaai app", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help=f"the server's port (default {DEFAULT_PORT})")
    ap.add_argument("--browser", action="store_true",
                    help="open the page in the default browser instead of an app window")
    args = ap.parse_args(argv)

    from antennaai.paths import data_root, ensure_data_root

    ensure_data_root()  # a packaged app has no writable tree until now
    if sys.stdout is None or sys.stderr is None:
        # a windowed .exe has no console: anything printed (the server's
        # warnings, a traceback) goes to a log file instead of failing
        log_dir = data_root() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stream = open(log_dir / "antenna-studio.log", "a", encoding="utf-8",  # noqa: SIM115
                      buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream

    server: Server | None = None
    port = args.port
    # a leftover copy with no window (closed but still running) is ended
    # first, so this launch starts fresh instead of joining it
    quit_leftover(port)
    info = _health(port)
    joinable = info is not None and (
        info.get("mode") == "web"                                   # antenna-web server
        or (info.get("mode") == "desktop" and info.get("windows", 0) > 0))   # live app
    if not joinable:
        # nothing there, something else, or an OLDER Antenna Studio that
        # cannot say what it is (a windowless leftover from before 0.6.6):
        # never join it, run our own server on a free port
        if not _port_free(port):
            port = _free_port()
        server = Server(port)
        if not server.start():
            raise RuntimeError(f"the Antenna Studio server did not start on port {port}")
    url = f"http://{HOST}:{port}/"

    try:
        if not args.browser and _window(url):
            if server is not None:
                server.stop()
            _end_process()
            return 0
        webbrowser.open(url)
        if server is not None:
            print(f"Antenna Studio is running at {url}\nStop it with Ctrl+C.", flush=True)
            server.wait()
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        if server is not None:
            server.stop()


def launch(port: int = DEFAULT_PORT, browser: bool = False) -> int:
    """Programmatic entry point: run the desktop app on ``port`` (default
    8738); ``browser=True`` opens the page in the default browser instead
    of an app window. The CLI equivalent is :func:`main`."""
    argv = ["--port", str(port)]
    if browser:
        argv.append("--browser")
    return main(argv)


def _end_process() -> None:
    """End the app now that its window is closed.

    2026-09-24: with every window closed, antenna-studio.exe kept running
    with no window -- an AI turn still waiting on the model, or the
    design-index thread, kept the process alive. It held the app's files,
    so two rebuilds failed half way, and the next launch joined that
    invisible old copy instead of starting the new one. Whatever is left
    is work for a window nobody can see: stop it all.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
