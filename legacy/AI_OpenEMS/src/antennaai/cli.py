"""Command-line interface: Product A (run) and Product B (agent) share core."""
import argparse
import json
import sys

from . import __version__


def _preflight(_args) -> int:
    from . import config
    ok = True

    def check(label, cond, detail=""):
        nonlocal ok
        print(f"[{'OK' if cond else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
        ok = ok and bool(cond)

    check("openEMS install", config.OPENEMS_DIR.exists(), str(config.OPENEMS_DIR))
    check("openEMS.exe", (config.OPENEMS_DIR / "openEMS.exe").exists())
    try:
        config.ensure_openems_dll_path()
        from CSXCAD import ContinuousStructure  # noqa: F401
        from openEMS import openEMS  # noqa: F401
        check("CSXCAD/openEMS bindings import", True)
    except Exception as exc:
        check("CSXCAD/openEMS bindings import", False, str(exc))
    try:
        import ollama
        from .agent import brain as brain_mod
        client = ollama.Client(host=config.ollama_host())
        models = [m.model for m in client.list().models]
        resolved, note = brain_mod.pick_model(models)
        check("Ollama reachable", True, f"{config.ollama_host()} — models: "
              f"{', '.join(models[:6]) or '(none)'}")
        if models:
            check("agent model usable", True,
                  f"will run: {resolved}" + (f" ({note})" if note else ""))
        else:
            check("agent model usable", False,
                  f"no local models — ollama pull {config.DEFAULT_MODEL}")
    except Exception as exc:
        check("Ollama reachable", False, str(exc))
    check("Sim archive", config.SIM_ARCHIVE.exists(), str(config.SIM_ARCHIVE))
    check("threads", config.THREADS > 1, f"{config.THREADS} threads")
    print("PREFLIGHT PASS" if ok else "PREFLIGHT FAIL")
    return 0 if ok else 1


def _selftest(_args) -> int:
    from .core import runner
    res = runner.run_antenna("dipole", {"freq_ghz": 2.45}, fast_mode=True)
    if "error" in res:
        print(json.dumps(res, indent=2))
        print("SELFTEST FAIL")
        return 1
    print(json.dumps({k: res[k] for k in ("run_dir", "min_s11_dB", "resonance_ghz",
                                          "realized_gain_dBi", "runtime_sec")}, indent=2))
    ok = res["min_s11_dB"] < 0 and 1.0 < res["realized_gain_dBi"] < 3.5
    print("SELFTEST PASS" if ok else "SELFTEST FAIL")
    return 0 if ok else 1


def _run(args) -> int:
    from .core import runner
    extra = {}
    for kv in args.set or []:
        k, _, v = kv.partition("=")
        try:
            extra[k] = float(v) if "." in v or "e" in v.lower() else int(v)
        except ValueError:
            extra[k] = v
    res = runner.run_antenna(args.type, extra, fast_mode=args.fast)
    print(json.dumps(res, indent=2))
    return 0 if "error" not in res else 1


def _agent(args) -> int:
    from . import config
    from .agent import brain as brain_mod
    from .agent.session import DesignSession

    model = args.model
    if not model:
        available = brain_mod.Brain().list_models()
        model, note = brain_mod.pick_model(available)
        if note:
            print(f"[model] {note}")

    def on_event(e):
        kind = e.get("kind")
        if kind == "simulation_result":
            r = e["result"]
            print(f"  -> S11={r.get('min_s11_dB', r.get('best_s11_dB'))} dB, "
                  f"gain={r.get('realized_gain_dBi', r.get('realized_gain_dBi_midband'))} dBi, "
                  f"dir={r.get('run_dir')}")
        elif kind == "final":
            b = e.get("best")
            if e.get("ok") and b:
                print(f"BEST: {b['antenna_type']} {b['parameters']} -> "
                      f"{b['metrics']}")
            else:
                print(f"FINAL: ok={e.get('ok')} reason={e.get('reason')} {e.get('message', '')}")
        elif kind == "summary":
            print(f"AGENT SUMMARY: {e.get('text', '')}")
        elif kind in ("status", "design", "feasibility", "tool_call", "reasoning",
                      "simulation_error", "specs_met", "error", "iteration"):
            payload = {k: v for k, v in e.items() if k != "kind"}
            print(f"[{kind}] {json.dumps(payload, default=str)}")

    session = DesignSession(model=model or config.DEFAULT_MODEL,
                            max_iterations=args.iters,
                            fast_mode=args.fast, on_event=on_event)
    result = session.run(args.prompt)
    return 0 if result.get("ok") else 1


def _knowledge(_args) -> int:
    from .core.knowledge import knowledge_context
    print(knowledge_context())
    return 0


def _gui(_args) -> int:
    from .gui.app import main as gui_main
    return gui_main()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="antennaai",
                                 description="AI-driven antenna design studio on openEMS")
    ap.add_argument("--version", action="version", version=f"antennaai {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("preflight", help="environment gate").set_defaults(fn=_preflight)
    sub.add_parser("selftest", help="tiny FDTD run through the facade").set_defaults(fn=_selftest)
    p_run = sub.add_parser("run", help="deterministic simulation (no LLM)")
    p_run.add_argument("--type", required=True,
                       choices=["patch", "dipole", "vivaldi", "horn"])
    p_run.add_argument("--freq", type=float, default=None)
    p_run.add_argument("--fast", action="store_true")
    p_run.add_argument("--set", action="append", metavar="KEY=VALUE",
                       help="extra numeric parameter, e.g. --set sub_er=2.2")
    p_run.set_defaults(fn=_run, freq=None)
    p_agent = sub.add_parser("agent", help="conversational design agent (Ollama)")
    p_agent.add_argument("prompt")
    p_agent.add_argument("--model", default=None)
    p_agent.add_argument("--iters", type=int, default=5)
    p_agent.add_argument("--fast", action="store_true")
    p_agent.set_defaults(fn=_agent)
    sub.add_parser("knowledge", help="print knowledge context fed to the agent").set_defaults(fn=_knowledge)
    sub.add_parser("gui", help="launch AntennaAI Studio (PySide6)").set_defaults(fn=_gui)

    args = ap.parse_args(argv)
    if getattr(args, "freq", None) is not None:
        args.set = list(args.set or []) + [f"freq_ghz={args.freq}"]
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
