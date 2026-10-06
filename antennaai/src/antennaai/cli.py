"""Antenna Studio command line. make is the work interface; this is what it calls."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path


def _fail(msg: str) -> None:
    print(f"FAIL  {msg}")


def _ok(msg: str) -> None:
    print(f"PASS  {msg}")


def cmd_preflight(_args) -> int:
    """Check solver, imports, dirs, model backend. No FDTD."""
    failures = 0
    from . import config, paths

    # 1. solver install
    exe = config.OPENEMS_DIR / "openEMS.exe"
    if config.OPENEMS_DIR.is_dir() and exe.is_file():
        _ok(f"openEMS install at {config.OPENEMS_DIR}")
    else:
        _fail(f"openEMS not found at {config.OPENEMS_DIR} (make install)")
        failures += 1
        return 1

    # 2. python bindings importable (DLL path bootstrap first)
    try:
        config.ensure_openems_dll_path()
        import CSXCAD  # noqa: F401

        _ok("CSXCAD python bindings import")
    except Exception as exc:  # noqa: BLE001
        _fail(f"CSXCAD import: {exc}")
        failures += 1
        return 1
    try:
        import openEMS  # noqa: F401

        _ok("openEMS python bindings import")
    except Exception as exc:  # noqa: BLE001
        _fail(f"openEMS import: {exc}")
        failures += 1

    # 3. writable roots
    try:
        config.ensure_runs_root()
        _ok(f"raw scratch root writable at {config.LOCAL_RUNS_ROOT}")
    except OSError as exc:
        _fail(f"raw scratch root: {exc}")
        failures += 1
    try:
        paths.ensure_data_root()
        _ok(f"data root at {paths.data_root()}")
    except OSError as exc:
        _fail(f"data root: {exc}")
        failures += 1

    # 4. model backend (warn only — sims run without it)
    try:
        from .agent.backends import connect_best

        brain, backend = connect_best()
        if brain is None:
            print("WARN  no model backend reachable (the web agent needs one; sims do not)")
        else:
            _ok(f"model backend {backend.label} -> {getattr(brain, 'model', '?')}")
    except Exception as exc:  # noqa: BLE001
        print(f"WARN  backend probe failed: {exc}")

    print("preflight:", "FAILED" if failures else "PASS")
    return 1 if failures else 0


def cmd_selftest(_args) -> int:
    """One fast 2.45 GHz dipole FDTD, end to end (~30 s)."""
    from .core import runner

    print("selftest: dipole @ 2.45 GHz (fast mesh)...")
    t0 = time.time()
    result = runner.run_antenna("dipole", {"freq_ghz": 2.45}, fast_mode=True)
    runtime = time.time() - t0
    if result.get("error"):
        _fail(f"selftest run errored: {result['error']}")
        return 1
    metrics = result.get("metrics", result)
    s11 = metrics.get("min_s11_dB")
    gain = metrics.get("realized_gain_dBi")
    res = metrics.get("resonance_ghz")
    print(f"  resonance {res} GHz, S11 min {s11} dB, realized gain {gain} dBi, "
          f"total {runtime:.1f}s")
    print(f"  run dir: {result.get('run_dir')}")
    ok = True
    if not (isinstance(s11, (int, float)) and s11 < 0):
        _fail("S11 min should be negative")
        ok = False
    if not (isinstance(gain, (int, float)) and 1.0 < gain < 3.5):
        _fail("realized gain should be ~2.15 dBi for a dipole")
        ok = False
    if ok:
        _ok("selftest PASS")
        return 0
    return 1


def cmd_run(args) -> int:
    from .core import runner

    params: dict = {}
    if args.freq_ghz is not None:
        params["freq_ghz"] = args.freq_ghz
    for pair in (args.extra or "").split():
        if "=" not in pair:
            _fail(f"--extra item {pair!r} is not k=v")
            return 2
        k, v = pair.split("=", 1)
        try:
            params[k] = float(v)
        except ValueError:
            params[k] = v
    result = runner.run_antenna(args.type, params, fast_mode=not args.full)
    if result.get("error"):
        _fail(result["error"])
        return 1
    metrics = result.get("metrics", result)
    print(f"run {result.get('run_dir')}")
    for key in ("resonance_ghz", "min_s11_dB", "best_s11_dB", "realized_gain_dBi",
                "realized_gain_dBi_midband", "vswr", "vswr_at_res", "bandwidth_10db_mhz"):
        if metrics.get(key) is not None:
            print(f"  {key}: {metrics[key]}")
    return 0


def cmd_agent(args) -> int:
    """Headless one-turn agent: same session/runner the web app uses."""
    from . import paths
    from .agent import backends
    from .agent.session import EditDesignSession
    from .core.design import DesignManager

    found = backends.connect_best()
    if found[0] is None:
        _fail("no model backend reachable (start Ollama)")
        return 1
    brain, _backend = found
    if args.model:
        brain = backends.make_brain(_backend, args.model)

    text = args.prompt
    if not text:
        _fail("--prompt required")
        return 2
    mgr = DesignManager(paths.designs_root())
    import re

    atype = next((t for t in ("patch", "dipole", "vivaldi", "horn")
                  if re.search(rf"\b{t}\b", text, re.I)), "patch")
    freq_m = re.search(r"([\d]+(?:\.[\d]+)?)\s*ghz", text, re.IGNORECASE)
    freq = float(freq_m.group(1)) if freq_m else None
    name = f"{atype}_{freq:g}GHz" if freq else f"{atype}_headless"
    n = 2
    unique = name
    while mgr.exists(unique):
        unique = f"{name}_{n}"
        n += 1
    design = mgr.create_blank(unique, antenna_type=atype, source="cli")
    if freq:
        design.target["freq_ghz"] = freq
        design.save()
    session = EditDesignSession(design, mgr)
    session.begin_turn()
    from .agent import runner as turn_runner

    result = turn_runner.run_turn(session, brain, text, effort="quick" if args.fast else "balanced")
    session.end_turn()
    if result.changed:
        session.render()
    print(result.said or "(the agent said nothing)")
    print(f"\ndesign: {design.meta_path}")
    return 0


def cmd_knowledge(_args) -> int:
    from .core.knowledge import knowledge_context

    print(knowledge_context())
    return 0


def cmd_gui(args) -> int:
    from . import desktop

    return desktop.launch(browser=args.browser)


def cmd_clean(_args) -> int:
    """Purge raw FDTD scratch only. Designs and published runs are kept."""
    import shutil

    from . import config, paths

    removed = 0
    if config.LOCAL_RUNS_ROOT.exists():
        for child in config.LOCAL_RUNS_ROOT.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
    scratch = Path(paths.data_root()) / "runs"
    if scratch.exists() and scratch.resolve() != config.LOCAL_RUNS_ROOT.resolve():
        for child in scratch.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
    print(f"purged {removed} raw scratch run dir(s) under "
          f"{config.LOCAL_RUNS_ROOT} (designs and published runs untouched)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="antennaai",
        description="Antenna Studio - chat-driven antenna design with real openEMS FDTD simulations")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("preflight", help="check solver, imports, dirs, model backend").set_defaults(fn=cmd_preflight)
    sub.add_parser("selftest", help="one fast dipole FDTD end to end").set_defaults(fn=cmd_selftest)

    p_run = sub.add_parser("run", help="one deterministic simulation (no LLM)")
    p_run.add_argument("--type", required=True, choices=("patch", "dipole", "vivaldi", "horn"))
    p_run.add_argument("--freq-ghz", type=float, default=None)
    p_run.add_argument("--full", action="store_true", help="production mesh instead of fast")
    p_run.add_argument("--extra", default="", help='extra k=v pairs, e.g. "sub_h=1.575"')
    p_run.set_defaults(fn=cmd_run)

    p_agent = sub.add_parser("agent", help="one headless agent turn")
    p_agent.add_argument("--prompt", required=True)
    p_agent.add_argument("--model", default=None)
    p_agent.add_argument("--fast", action="store_true")
    p_agent.set_defaults(fn=cmd_agent)

    sub.add_parser("knowledge", help="print the curated knowledge context").set_defaults(fn=cmd_knowledge)

    p_gui = sub.add_parser("gui", help="desktop window")
    p_gui.set_defaults(fn=cmd_gui)

    p_app = sub.add_parser("app", help="launch the app (desktop window or browser)")
    p_app.add_argument("--browser", action="store_true", help="default browser instead of the app window")
    p_app.add_argument("--port", type=int, default=8738)
    p_app.set_defaults(fn=None)  # handled directly in main(): needs the desktop module

    sub.add_parser("clean", help="purge raw FDTD scratch only").set_defaults(fn=cmd_clean)

    args = parser.parse_args(argv)
    if args.version:
        from . import __version__

        print(f"antennaai {__version__}")
        return 0
    if getattr(args, "cmd", None) == "app":
        from . import desktop

        return desktop.launch(port=args.port, browser=args.browser)
    if not hasattr(args, "fn"):
        parser.print_help()
        return 2
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
