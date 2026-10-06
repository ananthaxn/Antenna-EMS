import os
import time

if os.name == "nt":
    os.add_dll_directory(r"C:\opt\openEMS")

import matplotlib

matplotlib.use("Agg")

import numpy as np
import matplotlib.pyplot as plt

from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import C0


PROFILE = "sanity"
THREADS = 0
RUN_THREADS = os.cpu_count() if THREADS == 0 else THREADS
SETUP_ONLY = os.environ.get("OPENEMS_SETUP_ONLY", "0") == "1"

profiles = {
    "sanity": {
        "Nslots": 12,
        "mesh_res": 0.8,
        "air_x": 6.0,
        "air_y": 20.0,
        "air_z": 10.0,
        "freq_pts": 201,
        "pml": 6,
        "end_criteria": 1e-3,
        "nr_ts": int(2e5),
    }
}
cfg = profiles[PROFILE]

f0 = 10.5e9
f_span = 2.0e9
f_start = f0 - f_span / 2
f_stop = f0 + f_span / 2
er_quartz = 3.8
tanD_quartz = 1e-4

unit_mm = 1e-3
a = 13.28
b = 6.50
t_metal = 0.8

# Slightly stronger slot coupling for this diagnostic run. The original 0.60/0.90
# values are conservative and can leave a high-Q, weakly radiating guide.
slot_w = 0.90
delta0 = 1.40

lambda0_mm = C0 / f0 * 1e3
fc10 = (C0 / (2.0 * np.sqrt(er_quartz))) / (a * 1e-3)
lambda_d = (C0 / f0) / np.sqrt(er_quartz)
lambda_g = lambda_d / np.sqrt(1.0 - (fc10 / f0) ** 2)
lambda_g_mm = lambda_g * 1e3

slot_s = 0.5 * lambda_g_mm
slot_L = 0.50 * lambda_g_mm
margin = 0.25 * lambda_g_mm

Nslots = cfg["Nslots"]
mesh_res = cfg["mesh_res"]
guide_length_mm = margin + (Nslots - 1) * slot_s + margin

air_x = cfg["air_x"]
air_y = cfg["air_y"]
air_z = cfg["air_z"]
x_min, x_max = -air_x, a + air_x
y_min, y_max = -5.0, b + t_metal + air_y
z_min, z_max = -air_z, guide_length_mm + air_z

z_centers = margin + np.arange(Nslots) * slot_s
x_centers = (a / 2.0) + np.array(
    [+delta0 if i % 2 == 0 else -delta0 for i in range(Nslots)]
)

x_edges = np.concatenate([x_centers - slot_w / 2.0, x_centers + slot_w / 2.0])
z_edges = np.concatenate([z_centers - slot_L / 2.0, z_centers + slot_L / 2.0])

# Define ports before creating the grid, then hard-anchor every port plane in z.
port_thick = max(4 * mesh_res, 2.0)
port_gap = max(0.5, 10 * mesh_res)
p1_start = [0.0, 0.0, port_gap]
p1_stop = [a, b, port_gap + port_thick]
p2_stop = [a, b, guide_length_mm - port_gap]
p2_start = [0.0, 0.0, p2_stop[2] - port_thick]

FDTD = openEMS(NrTS=cfg["nr_ts"], EndCriteria=cfg["end_criteria"])
FDTD.SetGaussExcite(0.5 * (f_start + f_stop), 0.5 * (f_stop - f_start))
FDTD.SetBoundaryCond([f'PML_{cfg["pml"]}'] * 6)
FDTD.SetOverSampling(4)
FDTD.SetTimeStepFactor(0.95)

CSX = ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit_mm)

x_lines = sorted({x_min, -t_metal, 0.0, a, a + t_metal, x_max, *x_edges})
y_lines = [y_min, 0.0, b, b + t_metal, y_max]
z_lines = sorted(
    {
        z_min,
        0.0,
        guide_length_mm,
        z_max,
        p1_start[2],
        p1_stop[2],
        p2_start[2],
        p2_stop[2],
        *z_edges,
    }
)

mesh.AddLine("x", x_lines)
mesh.AddLine("y", y_lines)
mesh.AddLine("z", z_lines)
mesh.SmoothMeshLines("all", mesh_res, ratio=1.4)

pec = CSX.AddMetal("PEC")
quartz = CSX.AddMaterial("QUARTZ")
quartz_kappa = 2 * np.pi * f0 * 8.854187817e-12 * er_quartz * tanD_quartz
quartz.SetMaterialProperty(epsilon=er_quartz, kappa=quartz_kappa)
air = CSX.AddMaterial("AIR")

quartz.AddBox([0, 0, 0], [a, b, guide_length_mm])

pec.AddBox([-t_metal, 0, 0], [0, b, guide_length_mm])
pec.AddBox([a, 0, 0], [a + t_metal, b, guide_length_mm])
pec.AddBox([-t_metal, -t_metal, 0], [a + t_metal, 0, guide_length_mm])
pec.AddBox([-t_metal, b, 0], [a + t_metal, b + t_metal, guide_length_mm])

for zc, xc in zip(z_centers, x_centers, strict=False):
    prim = air.AddBox(
        [xc - slot_w / 2.0, b, zc - slot_L / 2.0],
        [xc + slot_w / 2.0, b + t_metal, zc + slot_L / 2.0],
    )
    prim.SetPriority(10)

port1 = FDTD.AddRectWaveGuidePort(
    port_nr=1,
    start=p1_start,
    stop=p1_stop,
    p_dir="z",
    a=a * unit_mm,
    b=b * unit_mm,
    mode_name="TE10",
    excite=1,
)
port2 = FDTD.AddRectWaveGuidePort(
    port_nr=2,
    start=p2_start,
    stop=p2_stop,
    p_dir="z",
    a=a * unit_mm,
    b=b * unit_mm,
    mode_name="TE10",
    excite=0,
)
port1.ref_index = np.sqrt(er_quartz)
port2.ref_index = np.sqrt(er_quartz)

out_dir = os.path.abspath(f"openems_quartz_diagnostic_{PROFILE}")
os.makedirs(out_dir, exist_ok=True)

print("[diagnostic] profile:", PROFILE)
print("[diagnostic] output:", out_dir)
print("[diagnostic] fc10 dielectric GHz:", fc10 / 1e9)
print("[diagnostic] fc10 air GHz:", C0 / (2.0 * a * 1e-3) / 1e9)
print("[diagnostic] lambda_g_mm:", lambda_g_mm)
print("[diagnostic] guide_length_mm:", guide_length_mm)
print("[diagnostic] port1 z:", p1_start[2], p1_stop[2])
print("[diagnostic] port2 z:", p2_start[2], p2_stop[2])
print(
    "[diagnostic] port z anchored:",
    all(v in z_lines for v in [p1_start[2], p1_stop[2], p2_start[2], p2_stop[2]]),
)
print("[diagnostic] threads:", RUN_THREADS)
print("[diagnostic] setup_only:", SETUP_ONLY)

t0 = time.time()
FDTD.Run(out_dir, cleanup=True, setup_only=SETUP_ONLY, verbose=2, numThreads=RUN_THREADS)
t1 = time.time()

if SETUP_ONLY:
    print("[diagnostic] setup-only complete")
    raise SystemExit(0)

freq = np.linspace(f_start, f_stop, cfg["freq_pts"])
port1.CalcPort(out_dir, freq)
port2.CalcPort(out_dir, freq)

S11 = port1.uf_ref / port1.uf_inc
S21 = port2.uf_ref / port1.uf_inc
Zin = port1.uf_tot / port1.if_tot

idx_f0 = int(np.argmin(np.abs(freq - f0)))
s11_f0_db = 20 * np.log10(np.abs(S11[idx_f0]))
s21_f0_db = 20 * np.log10(np.abs(S21[idx_f0]))

plt.figure(figsize=(8, 4.8))
plt.plot(freq * 1e-9, 20 * np.log10(np.abs(S11)), label="|S11|")
plt.plot(freq * 1e-9, 20 * np.log10(np.abs(S21)), "--", label="|S21|")
plt.axvline(f0 * 1e-9, color="k", linestyle=":", linewidth=1)
plt.grid(True)
plt.legend()
plt.xlabel("Frequency (GHz)")
plt.ylabel("Magnitude (dB)")
plt.title("Quartz Slotted Waveguide Diagnostic S-Parameters")
plt.savefig(os.path.join(out_dir, "s_parameters.png"), dpi=180, bbox_inches="tight")

plt.figure(figsize=(8, 4.8))
plt.plot(freq * 1e-9, np.real(Zin), label="Re{Zin}")
plt.plot(freq * 1e-9, np.imag(Zin), "--", label="Im{Zin}")
plt.axvline(f0 * 1e-9, color="k", linestyle=":", linewidth=1)
plt.grid(True)
plt.legend()
plt.xlabel("Frequency (GHz)")
plt.ylabel("Ohms")
plt.title("Quartz Slotted Waveguide Diagnostic Input Impedance")
plt.savefig(os.path.join(out_dir, "input_impedance.png"), dpi=180, bbox_inches="tight")

plt.figure(figsize=(8.4, 2.8))
plt.fill_between(
    [0, a],
    [0, 0],
    [guide_length_mm, guide_length_mm],
    color="#dddddd",
    alpha=0.5,
    step="pre",
)
for zc, xc in zip(z_centers, x_centers, strict=False):
    plt.gca().add_patch(
        plt.Rectangle(
            (xc - slot_w / 2.0, zc - slot_L / 2.0),
            slot_w,
            slot_L,
            fc="#3355ff",
            ec="k",
            linewidth=0.8,
        )
    )
plt.xlim(-2, a + 2)
plt.ylim(-5, guide_length_mm + 5)
plt.gca().invert_yaxis()
plt.xlabel("x (mm)")
plt.ylabel("z (mm)")
plt.title("Diagnostic Slot Layout")
plt.grid(True)
plt.savefig(os.path.join(out_dir, "slot_layout.png"), dpi=180, bbox_inches="tight")

summary = os.path.join(out_dir, "summary.txt")
with open(summary, "w", encoding="utf-8") as fh:
    fh.write(f"profile={PROFILE}\n")
    fh.write(f"runtime_s={t1 - t0:.3f}\n")
    fh.write(f"fc10_dielectric_GHz={fc10 / 1e9:.6f}\n")
    fh.write(f"fc10_air_GHz={C0 / (2.0 * a * 1e-3) / 1e9:.6f}\n")
    fh.write(f"lambda_g_mm={lambda_g_mm:.6f}\n")
    fh.write(f"guide_length_mm={guide_length_mm:.6f}\n")
    fh.write(f"Nslots={Nslots}\n")
    fh.write(f"slot_w_mm={slot_w:.6f}\n")
    fh.write(f"slot_L_mm={slot_L:.6f}\n")
    fh.write(f"delta0_mm={delta0:.6f}\n")
    fh.write(f"tanD_quartz={tanD_quartz:.6g}\n")
    fh.write(f"port1_z_mm={p1_start[2]:.6f},{p1_stop[2]:.6f}\n")
    fh.write(f"port2_z_mm={p2_start[2]:.6f},{p2_stop[2]:.6f}\n")
    fh.write(f"S11_f0_dB={s11_f0_db:.6f}\n")
    fh.write(f"S21_f0_dB={s21_f0_db:.6f}\n")
    fh.write(f"Zin_f0_real_ohm={np.real(Zin[idx_f0]):.6f}\n")
    fh.write(f"Zin_f0_imag_ohm={np.imag(Zin[idx_f0]):.6f}\n")

print(open(summary, encoding="utf-8").read())
