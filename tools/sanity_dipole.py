# Machine sanity check: free-space resonant dipole at 2.45 GHz.
# Exercises the full pipeline: FDTD run -> CalcPort (S11/Zin) -> NF2FF (gain) -> plot.
# Coarse on purpose: prove the toolchain, not the physics accuracy.
import os

import numpy as np

OPEMS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'tools', 'openEMS'))
os.add_dll_directory(OPEMS)
os.environ['PATH'] = OPEMS + os.pathsep + os.environ.get('PATH', '')

from CSXCAD import ContinuousStructure
from openEMS import openEMS

SIM_PATH = os.path.abspath(os.path.join(
    os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'antennaai', 'runs', 'sanity_dipole'))
os.makedirs(SIM_PATH, exist_ok=True)

f0 = 2.45e9
fc = 0.5e9

CSX = ContinuousStructure()
grid = CSX.GetGrid()
grid.SetDeltaUnit(1e-3)  # mm

# dipole: two arms of ~29 mm each, 2 mm feed gap at center, thin square rod
L_half = 29.0
R = 0.5
GAP = 2.0
# simulation domain: x/y/z in mm; NF2FF box must sit fully inside
grid.AddLine('x', np.arange(-50, 50.1, 2.5))
grid.AddLine('y', np.arange(-25, 25.1, 2.5))
grid.AddLine('z', np.arange(-75, 75.1, 2.5))
grid.AddLine('x', [-R, R])
grid.AddLine('z', [-L_half, -GAP / 2, GAP / 2, L_half])
grid.SmoothMeshLines('all', 1.4)

met = CSX.AddMetal('dipole')
# upper arm
met.AddBox([-R, -R, GAP / 2], [R, R, L_half])
# lower arm (feed gap left open between them)
met.AddBox([-R, -R, -L_half], [R, R, -GAP / 2])

FDTD = openEMS(NrTS=12000, EndCriteria=1e-3)
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['MUR'] * 6)
FDTD.SetCSX(CSX)
port = FDTD.AddLumpedPort(1, 50.0, [-R, -R, -GAP / 2], [R, R, GAP / 2], 'z', excite=True)
nf2ff = FDTD.CreateNF2FFBox('nf2ff', [-40, -20, -65], [40, 20, 65])

print('Running FDTD (numThreads=32) ...', flush=True)
FDTD.Run(SIM_PATH, numThreads=32)
print('FDTD done.', flush=True)

f = np.linspace(f0 - fc, f0 + fc, 101)
port.CalcPort(SIM_PATH, f)
Zin = port.uf_tot / port.if_tot
s11 = port.uf_ref / port.uf_inc
s11_db = 20 * np.log10(np.abs(s11))
i0 = np.argmin(abs(f - f0))
print('Zin @2.45GHz = %.1f + j%.1f ohm (thin lambda/2 dipole ~73+j42)' % (Zin[i0].real, Zin[i0].imag))
print('S11 min = %.1f dB at %.3f GHz' % (s11_db.min(), f[np.argmin(s11_db)] / 1e9))

theta = np.arange(0, 180.1, 2.0)
phi = np.array([0.0, 90.0])
res = nf2ff.CalcNF2FF(SIM_PATH, f, theta, phi, center=[0, 0, 0])
i0 = np.argmin(abs(res.freq - f0))
Dmax_dBi = 10 * np.log10(res.Dmax[i0])
print('Directivity @2.45GHz = %.2f dBi (expect ~2.15 dBi for lambda/2 dipole)' % Dmax_dBi)

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(7, 4))
ax.plot(f / 1e9, s11_db, 'b-', lw=2)
ax.axvline(2.45, color='r', ls='--', alpha=0.5)
ax.set_xlabel('Frequency (GHz)')
ax.set_ylabel('S11 (dB)')
ax.set_title('Sanity dipole S11')
ax.grid(True, alpha=0.3)
fig.tight_layout()
fig.savefig(os.path.join(SIM_PATH, 's11.png'), dpi=120)
print('Plot written:', os.path.join(SIM_PATH, 's11.png'))

ok = s11_db.min() < 0 and Dmax_dBi > 1.0 and Dmax_dBi < 3.5
print('SANITY PASS' if ok else 'SANITY FAIL')
