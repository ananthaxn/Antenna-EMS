"""LLM-facing tool schemas and dispatch into the core runner.

The model only ever proposes numeric parameters here. Validation, ranges and
FDTD execution all live in antennaai.core (tested, no LLM).
"""
import json

from ..core import runner, knowledge

ANTENNA_PARAM_SPECS = {
    "patch": {
        "freq_ghz": "Center design frequency in GHz (e.g. 2.4)",
        "patch_W": "Patch width in mm (optional; auto-sized from Bahl & Trivedi if omitted or >20% off)",
        "patch_L": "Patch length in mm (optional; same auto-sizing)",
        "sub_er": "Substrate relative permittivity (default 4.3)",
        "sub_h": "Substrate height in mm (default 1.524)",
    },
    "dipole": {
        "freq_ghz": "Center design frequency in GHz",
        "length_mm": "Total dipole tip-to-tip length in mm (default 0.47*lambda)",
        "wire_radius_mm": "Wire/rod radius in mm (default 0.5)",
    },
    "vivaldi": {
        "stub_R": "Radial stub radius in mm (2-40). Golden prior result used 6.0",
        "cross_offset": "Cavity-to-taper offset in mm (2-60). Golden prior result used 6.0",
        "cavity_y": "Cavity center y position in mm (-120..0), optional",
        "freq_start_ghz": "Band start in GHz (required)",
        "freq_stop_ghz": "Band stop in GHz (required, must be > start)",
    },
    "horn": {
        "freq_ghz": "Center design frequency in GHz (WR-42 feed: 18-26 GHz)",
        "aperture_W": "Aperture width in mm (default 60)",
        "aperture_H": "Aperture height in mm (default 45)",
        "flare_length": "Flare length in mm (default 50)",
    },
}


def tool_defs() -> list:
    """OpenAI-style tool schemas for ollama.chat(tools=...)."""
    defs = []
    for atype, spec in ANTENNA_PARAM_SPECS.items():
        props = {}
        required = []
        for name, desc in spec.items():
            req = name == "freq_ghz" or (
                atype == "vivaldi" and name.startswith("freq_"))
            props[name] = {"type": "number", "description": desc}
            if req:
                required.append(name)
        defs.append({
            "type": "function",
            "function": {
                "name": f"run_{atype}_simulation",
                "description": (f"Run a full openEMS FDTD simulation of a {atype} antenna "
                                f"with the given dimensions and return S11/gain metrics."),
                "parameters": {
                    "type": "object",
                    "properties": props,
                    "required": required,
                },
            },
        })
    return defs


def dispatch_tool(name: str, arguments: dict, fast_mode: bool = False) -> dict:
    """Execute a tool call through the validated core runner."""
    if not name.startswith("run_") or not name.endswith("_simulation"):
        return {"error": f"Unknown tool {name!r}"}
    atype = name[len("run_"):-len("_simulation")]
    return runner.run_antenna(atype, arguments, fast_mode=fast_mode)


def score(result: dict) -> float:
    """Higher is better. Used to track the best design across iterations.

    Match quality gates the score: anything short of -15 dB costs 2 dB of
    penalty per missing dB; beyond -15 dB only gain matters.
    """
    if "error" in result:
        return -1e9
    s11 = float(result.get("min_s11_dB", result.get("best_s11_dB", 0.0)))
    gain = float(result.get("realized_gain_dBi",
                            result.get("realized_gain_dBi_midband", 0.0)))
    penalty = 0.0 if s11 <= -15.0 else (s11 + 15.0) * 2.0
    return gain - penalty


def specs_met(result: dict, target_s11_db: float, target_gain_dBi: float | None) -> bool:
    if "error" in result:
        return False
    s11 = result.get("min_s11_dB", result.get("best_s11_dB", 0.0))
    if float(s11) > float(target_s11_db):
        return False
    if target_gain_dBi is not None:
        gain = result.get("realized_gain_dBi",
                          result.get("realized_gain_dBi_midband", 0.0))
        if float(gain) < float(target_gain_dBi):
            return False
    return True


def format_result_for_llm(result: dict) -> str:
    slim = {k: v for k, v in result.items() if k != "plots"}
    return json.dumps(slim, indent=2)
