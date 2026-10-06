"""Parameter validation + dispatch to the antenna facade. The LLM never calls builders directly."""
import time

from . import antennas

PARAM_RANGES = {
    "patch": {
        "freq_ghz": (0.1, 40.0), "patch_W": (1.0, 500.0), "patch_L": (1.0, 500.0),
        "sub_er": (1.0, 12.0), "sub_h": (0.127, 6.0), "sub_W": (10.0, 500.0),
        "sub_L": (10.0, 500.0),
    },
    "dipole": {
        "freq_ghz": (0.03, 40.0), "length_mm": (1.0, 5000.0),
        "wire_radius_mm": (0.1, 20.0),
    },
    "vivaldi": {
        "stub_R": (2.0, 40.0), "cross_offset": (2.0, 60.0), "cavity_y": (-120.0, 0.0),
        "freq_start_ghz": (0.1, 15.0), "freq_stop_ghz": (0.2, 18.0),
    },
    "horn": {
        "freq_ghz": (1.0, 40.0), "aperture_W": (10.0, 500.0),
        "aperture_H": (10.0, 500.0), "flare_length": (20.0, 500.0),
    },
}

VALID_PARAMS = {k: set(v) | {"fast_mode", "run_tag"} for k, v in PARAM_RANGES.items()}


def validate_params(antenna_type: str, params: dict) -> tuple:
    """Returns (clean_params, errors, warnings).

    Out-of-range/numeric keys are errors; unknown keys are dropped with a
    warning (a misspelled parameter name must be visible, not silent).
    """
    ranges = PARAM_RANGES.get(antenna_type)
    if ranges is None:
        return {}, [f"Unknown antenna type '{antenna_type}'. Supported: {sorted(PARAM_RANGES)}"], []
    clean, errors, warnings = {}, [], []
    for k, v in params.items():
        if v is None:
            continue
        if k in ("fast_mode", "run_tag"):
            clean[k] = v
            continue
        if k not in ranges:
            warnings.append(f"Unknown parameter '{k}' for {antenna_type} (dropped)")
            continue  # silently drop unknown keys
        lo, hi = ranges[k]
        try:
            fv = float(v)
        except (TypeError, ValueError):
            errors.append(f"{k}={v!r} is not numeric")
            continue
        if not (lo <= fv <= hi):
            errors.append(f"{k}={fv} outside allowed range [{lo}, {hi}]")
            continue
        clean[k] = fv
    return clean, errors, warnings


def required_keys_satisfied(antenna_type: str, params: dict) -> bool:
    """vivaldi needs a valid band; others have defaults for everything."""
    if antenna_type == "vivaldi":
        fs = params.get("freq_start_ghz")
        fp = params.get("freq_stop_ghz")
        if fs is None or fp is None or float(fp) <= float(fs):
            return False
    return True


def run_antenna(antenna_type: str, params: dict, fast_mode: bool = False) -> dict:
    """Single entry point: validate, dispatch, time it, normalize errors."""
    t0 = time.time()
    atype = str(antenna_type).lower().strip()
    clean, errors, warnings = validate_params(atype, params)
    if errors:
        out = {"error": "; ".join(errors), "antenna_type": atype}
        if warnings:
            out["warnings"] = warnings
        return out
    if not required_keys_satisfied(atype, clean):
        out = {"error": "vivaldi requires freq_stop_ghz > freq_start_ghz",
               "antenna_type": atype}
        if warnings:
            out["warnings"] = warnings
        return out
    clean["fast_mode"] = bool(fast_mode)
    fn = antennas.SIMULATORS[atype]
    try:
        result = fn(**clean)
    except Exception as exc:  # surface solver failures to the agent as data
        import traceback
        traceback.print_exc()
        out = {"error": f"{type(exc).__name__}: {exc}", "antenna_type": atype,
               "parameters": clean}
        if warnings:
            out["warnings"] = warnings
        return out
    if warnings:
        result["warnings"] = warnings
    result["runtime_sec"] = round(time.time() - t0, 1)
    return result
