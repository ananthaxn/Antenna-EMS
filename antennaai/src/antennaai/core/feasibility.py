"""Physics feasibility pre-checks. Advisory output; the agent loop decides what to do."""
import math

C0 = 299792458.0


def _chu_dmax(freq_ghz: float, volume_m3: float) -> float:
    """Maximum directivity of an antenna in a given sphere volume (Chu/Harrington)."""
    ka = (2 * math.pi * freq_ghz * 1e9 / C0) * (3 * volume_m3 / (4 * math.pi)) ** (1 / 3)
    if ka <= 0:
        return 0.0
    return float((ka ** 2 + 2 * ka) ** 2)


def check_feasibility(antenna_type: str, freq_ghz: float, gain_dBi: float | None = None,
                      s11_db: float | None = None, size_limit_mm: tuple | None = None,
                      aperture_W_mm: float | None = None,
                      aperture_H_mm: float | None = None) -> dict:
    """Returns {feasible, problems[], notes[]} — problems are hard physics violations."""
    problems, notes = [], []
    f = float(freq_ghz)
    if not (0.03 <= f <= 40.0):
        problems.append(f"Frequency {f} GHz outside openEMS practical range 0.03-40 GHz")
        return {"feasible": False, "problems": problems, "notes": notes}
    lam_mm = C0 / (f * 1e9) * 1e3

    if s11_db is not None and float(s11_db) >= 0:
        problems.append(f"S11 target {s11_db} dB is not a reflection requirement (want negative, e.g. -10)")

    if antenna_type == "patch":
        if gain_dBi is not None and float(gain_dBi) > 9.5:
            problems.append(f"Single patch cannot reach {gain_dBi} dBi (practical max ~9 dBi); use an array")
        notes.append(f"Patch is ~lambda/2 on substrate; expect ~{lam_mm / 2:.1f} mm scale")
    elif antenna_type == "dipole":
        if gain_dBi is not None and float(gain_dBi) > 2.4:
            problems.append(f"Single dipole max ~2.15 dBi; {gain_dBi} dBi needs a collinear array")
        notes.append(f"Half-wave dipole length ~0.47*lambda = {0.47 * lam_mm:.1f} mm")
    elif antenna_type == "vivaldi":
        if gain_dBi is not None and float(gain_dBi) > 15.0:
            problems.append(f"Vivaldi on a 180x200 mm board tops out around 12-14 dBi; {gain_dBi} dBi needs a longer aperture")
        notes.append("Vivaldi gain scales with aperture length; expect 8-14 dBi for 1.5-2 wavelength boards")
    elif antenna_type == "horn":
        if gain_dBi is not None:
            # gain from aperture area: G = 4*pi*A_eff/lambda^2, eff ~0.5
            aw = float(aperture_W_mm) if aperture_W_mm is not None else 60.0
            ah = float(aperture_H_mm) if aperture_H_mm is not None else 45.0
            area_mm2 = aw * ah
            g_ap = 10 * math.log10(4 * math.pi * (0.5 * area_mm2 * 1e-6) / (lam_mm * 1e-3) ** 2)
            if float(gain_dBi) > g_ap + 3:
                problems.append(f"{gain_dBi} dBi needs aperture area beyond the default 60x45 mm "
                                f"(~{g_ap:.0f} dBi); enlarge aperture_W/H or flare_length")
        notes.append(f"WR-42 waveguide feed is usable 18-26 GHz; at {f} GHz check single-mode operation")
    else:
        problems.append(f"Unknown antenna type {antenna_type!r}")

    if size_limit_mm is not None:
        notes.append(f"Size constraint noted: {size_limit_mm} mm (enforced by the designer, not the solver)")
    return {"feasible": not problems, "problems": problems, "notes": notes}
