import { useState, useMemo, useCallback, useRef } from "react";

const ANTENNA_TYPES = {
  patch: {
    name: "Rectangular Patch",
    icon: "▬",
    desc: "Simple microstrip patch antenna, ideal for 2.4 GHz WiFi/Bluetooth",
    params: [
      { key: "patch_width", label: "Patch Width (mm)", default: 32, min: 5, max: 100, step: 0.5, group: "Patch" },
      { key: "patch_length", label: "Patch Length (mm)", default: 40, min: 5, max: 100, step: 0.5, group: "Patch" },
      { key: "substrate_epsR", label: "Substrate εr", default: 3.38, min: 1, max: 12, step: 0.01, group: "Substrate" },
      { key: "substrate_thickness", label: "Substrate Thickness (mm)", default: 1.524, min: 0.1, max: 10, step: 0.01, group: "Substrate" },
      { key: "substrate_width", label: "Substrate Width (mm)", default: 60, min: 10, max: 200, step: 1, group: "Substrate" },
      { key: "substrate_length", label: "Substrate Length (mm)", default: 60, min: 10, max: 200, step: 1, group: "Substrate" },
      { key: "substrate_kappa_factor", label: "Loss Tangent (×10⁻³)", default: 1.0, min: 0, max: 50, step: 0.1, group: "Substrate" },
      { key: "substrate_cells", label: "Substrate Mesh Cells", default: 4, min: 2, max: 10, step: 1, group: "Substrate" },
      { key: "feed_pos", label: "Feed Position X (mm)", default: -6, min: -50, max: 50, step: 0.5, group: "Feed" },
      { key: "feed_R", label: "Feed Impedance (Ω)", default: 50, min: 10, max: 300, step: 1, group: "Feed" },
      { key: "f0", label: "Center Frequency (GHz)", default: 2.0, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 1.0, min: 0.1, max: 15, step: 0.1, group: "Simulation" },
      { key: "SimBox_x", label: "Sim Box X (mm)", default: 200, min: 50, max: 600, step: 10, group: "Simulation" },
      { key: "SimBox_y", label: "Sim Box Y (mm)", default: 200, min: 50, max: 600, step: 10, group: "Simulation" },
      { key: "SimBox_z", label: "Sim Box Z (mm)", default: 150, min: 50, max: 600, step: 10, group: "Simulation" },
      { key: "NrTS", label: "Max Timesteps", default: 30000, min: 1000, max: 200000, step: 1000, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
  helical: {
    name: "Helical Antenna",
    icon: "🌀",
    desc: "Circular polarization helix for satellite & GPS links",
    params: [
      { key: "Helix_radius", label: "Helix Radius (mm)", default: 20, min: 5, max: 100, step: 1, group: "Helix" },
      { key: "Helix_turns", label: "Number of Turns", default: 10, min: 2, max: 30, step: 1, group: "Helix" },
      { key: "Helix_pitch", label: "Helix Pitch (mm)", default: 30, min: 5, max: 100, step: 1, group: "Helix" },
      { key: "Helix_mesh_res", label: "Helix Mesh Res (mm)", default: 3, min: 1, max: 10, step: 0.5, group: "Helix" },
      { key: "gnd_radius_factor", label: "Ground Radius (×λ/2)", default: 1.0, min: 0.3, max: 2, step: 0.1, group: "Ground" },
      { key: "feed_heigth", label: "Feed Height (mm)", default: 3, min: 1, max: 20, step: 0.5, group: "Feed" },
      { key: "feed_R", label: "Feed Impedance (Ω)", default: 120, min: 10, max: 300, step: 1, group: "Feed" },
      { key: "f0", label: "Center Frequency (GHz)", default: 2.4, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 0.5, min: 0.1, max: 15, step: 0.1, group: "Simulation" },
      { key: "SimBox_factor", label: "Sim Box (×λ)", default: 2.0, min: 1, max: 5, step: 0.1, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
  bent_patch: {
    name: "Bent Patch (Cylindrical)",
    icon: "◠",
    desc: "Conformal patch on cylindrical surface using cylindrical mesh",
    params: [
      { key: "patch_width", label: "Patch Width (mm)", default: 32, min: 5, max: 100, step: 0.5, group: "Patch" },
      { key: "patch_length", label: "Patch Length (mm)", default: 40, min: 5, max: 100, step: 0.5, group: "Patch" },
      { key: "patch_radius", label: "Bend Radius (mm)", default: 50, min: 10, max: 300, step: 1, group: "Patch" },
      { key: "substrate_epsR", label: "Substrate εr", default: 3.38, min: 1, max: 12, step: 0.01, group: "Substrate" },
      { key: "substrate_thickness", label: "Substrate Thickness (mm)", default: 1.524, min: 0.1, max: 10, step: 0.01, group: "Substrate" },
      { key: "substrate_width", label: "Substrate Width (mm)", default: 80, min: 10, max: 200, step: 1, group: "Substrate" },
      { key: "substrate_length", label: "Substrate Length (mm)", default: 90, min: 10, max: 200, step: 1, group: "Substrate" },
      { key: "substrate_cells", label: "Substrate Mesh Cells", default: 4, min: 2, max: 10, step: 1, group: "Substrate" },
      { key: "feed_pos", label: "Feed Position (mm)", default: -5.5, min: -50, max: 50, step: 0.5, group: "Feed" },
      { key: "feed_R", label: "Feed Impedance (Ω)", default: 50, min: 10, max: 300, step: 1, group: "Feed" },
      { key: "f0", label: "Center Frequency (GHz)", default: 2.0, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 1.0, min: 0.1, max: 15, step: 0.1, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
  vivaldi: {
    name: "Vivaldi (Tapered Slot)",
    icon: "⟩",
    desc: "Ultra-wideband tapered slot antenna for radar & imaging",
    params: [
      { key: "substrate_width", label: "Substrate Width (mm)", default: 100, min: 20, max: 300, step: 1, group: "Substrate" },
      { key: "substrate_length", label: "Substrate Length (mm)", default: 120, min: 20, max: 300, step: 1, group: "Substrate" },
      { key: "substrate_epsR", label: "Substrate εr", default: 3.38, min: 1, max: 12, step: 0.01, group: "Substrate" },
      { key: "substrate_thickness", label: "Substrate Thickness (mm)", default: 1.524, min: 0.1, max: 10, step: 0.01, group: "Substrate" },
      { key: "substrate_cells", label: "Substrate Mesh Cells", default: 4, min: 2, max: 10, step: 1, group: "Substrate" },
      { key: "slot_width", label: "Slot Opening (mm)", default: 0.5, min: 0.1, max: 5, step: 0.1, group: "Taper" },
      { key: "taper_length", label: "Taper Length (mm)", default: 80, min: 10, max: 250, step: 1, group: "Taper" },
      { key: "opening_rate", label: "Opening Rate", default: 0.05, min: 0.01, max: 0.2, step: 0.005, group: "Taper" },
      { key: "cavity_radius", label: "Cavity Radius (mm)", default: 5, min: 1, max: 20, step: 0.5, group: "Taper" },
      { key: "feed_R", label: "Feed Impedance (Ω)", default: 50, min: 10, max: 300, step: 1, group: "Feed" },
      { key: "f0", label: "Center Frequency (GHz)", default: 5.0, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 4.0, min: 0.1, max: 20, step: 0.1, group: "Simulation" },
      { key: "NrTS", label: "Max Timesteps", default: 40000, min: 1000, max: 200000, step: 1000, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
  dipole: {
    name: "Half-Wave Dipole",
    icon: "│",
    desc: "Classic λ/2 dipole — the reference antenna for gain measurements",
    params: [
      { key: "dipole_length", label: "Dipole Length (mm)", default: 60, min: 5, max: 500, step: 1, group: "Dipole" },
      { key: "wire_radius", label: "Wire Radius (mm)", default: 0.5, min: 0.1, max: 5, step: 0.1, group: "Dipole" },
      { key: "feed_R", label: "Feed Impedance (Ω)", default: 73, min: 10, max: 300, step: 1, group: "Feed" },
      { key: "gap_width", label: "Feed Gap (mm)", default: 1, min: 0.2, max: 10, step: 0.1, group: "Feed" },
      { key: "f0", label: "Center Frequency (GHz)", default: 2.4, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 1.0, min: 0.1, max: 15, step: 0.1, group: "Simulation" },
      { key: "SimBox_factor", label: "Sim Box (×λ)", default: 1.5, min: 1, max: 5, step: 0.1, group: "Simulation" },
      { key: "NrTS", label: "Max Timesteps", default: 30000, min: 1000, max: 200000, step: 1000, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
  monopole: {
    name: "Quarter-Wave Monopole",
    icon: "⊥",
    desc: "λ/4 monopole on ground plane — compact omnidirectional radiator",
    params: [
      { key: "monopole_length", label: "Monopole Length (mm)", default: 30, min: 2, max: 300, step: 0.5, group: "Monopole" },
      { key: "wire_radius", label: "Wire Radius (mm)", default: 0.5, min: 0.1, max: 5, step: 0.1, group: "Monopole" },
      { key: "gnd_size", label: "Ground Plane Size (mm)", default: 100, min: 20, max: 500, step: 5, group: "Ground" },
      { key: "feed_R", label: "Feed Impedance (Ω)", default: 50, min: 10, max: 300, step: 1, group: "Feed" },
      { key: "f0", label: "Center Frequency (GHz)", default: 2.4, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 1.0, min: 0.1, max: 15, step: 0.1, group: "Simulation" },
      { key: "SimBox_factor", label: "Sim Box (×λ)", default: 1.5, min: 1, max: 5, step: 0.1, group: "Simulation" },
      { key: "NrTS", label: "Max Timesteps", default: 30000, min: 1000, max: 200000, step: 1000, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
  bowtie: {
    name: "Bowtie Antenna",
    icon: "⋈",
    desc: "Wideband planar bowtie — simple and broadband",
    params: [
      { key: "arm_length", label: "Arm Length (mm)", default: 30, min: 5, max: 150, step: 1, group: "Bowtie" },
      { key: "flare_angle", label: "Flare Angle (°)", default: 60, min: 20, max: 160, step: 5, group: "Bowtie" },
      { key: "gap_width", label: "Feed Gap (mm)", default: 1, min: 0.2, max: 10, step: 0.1, group: "Bowtie" },
      { key: "substrate_epsR", label: "Substrate εr", default: 3.38, min: 1, max: 12, step: 0.01, group: "Substrate" },
      { key: "substrate_thickness", label: "Substrate Thickness (mm)", default: 1.524, min: 0.1, max: 10, step: 0.01, group: "Substrate" },
      { key: "substrate_cells", label: "Substrate Mesh Cells", default: 4, min: 2, max: 10, step: 1, group: "Substrate" },
      { key: "feed_R", label: "Feed Impedance (Ω)", default: 50, min: 10, max: 300, step: 1, group: "Feed" },
      { key: "f0", label: "Center Frequency (GHz)", default: 3.0, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 2.5, min: 0.1, max: 15, step: 0.1, group: "Simulation" },
      { key: "NrTS", label: "Max Timesteps", default: 30000, min: 1000, max: 200000, step: 1000, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
  horn: {
    name: "Pyramidal Horn",
    icon: "◁",
    desc: "High-gain pyramidal horn for microwave bands & calibration",
    params: [
      { key: "wg_width", label: "Waveguide Width a (mm)", default: 72.14, min: 10, max: 200, step: 0.5, group: "Waveguide" },
      { key: "wg_height", label: "Waveguide Height b (mm)", default: 34.04, min: 5, max: 100, step: 0.5, group: "Waveguide" },
      { key: "wg_length", label: "Waveguide Length (mm)", default: 60, min: 10, max: 200, step: 1, group: "Waveguide" },
      { key: "horn_width", label: "Horn Aperture Width (mm)", default: 150, min: 30, max: 500, step: 5, group: "Horn" },
      { key: "horn_height", label: "Horn Aperture Height (mm)", default: 100, min: 20, max: 400, step: 5, group: "Horn" },
      { key: "horn_length", label: "Horn Flare Length (mm)", default: 120, min: 20, max: 400, step: 5, group: "Horn" },
      { key: "f0", label: "Center Frequency (GHz)", default: 3.0, min: 0.1, max: 30, step: 0.1, group: "Simulation" },
      { key: "fc", label: "Bandwidth (GHz)", default: 1.5, min: 0.1, max: 15, step: 0.1, group: "Simulation" },
      { key: "NrTS", label: "Max Timesteps", default: 40000, min: 1000, max: 200000, step: 1000, group: "Simulation" },
      { key: "EndCriteria", label: "End Criteria (dB)", default: -40, min: -60, max: -20, step: 5, group: "Simulation" },
    ],
  },
};

// --- Code generators ---

function genPatch(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Rectangular Patch Antenna
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *

from CSXCAD  import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Simp_Patch')
post_proc_only = False

patch_width  = ${p.patch_width}
patch_length = ${p.patch_length}

substrate_epsR      = ${p.substrate_epsR}
substrate_kappa     = ${p.substrate_kappa_factor}e-3 * 2*pi*2.45e9 * EPS0*${p.substrate_epsR}
substrate_width     = ${p.substrate_width}
substrate_length    = ${p.substrate_length}
substrate_thickness = ${p.substrate_thickness}
substrate_cells     = ${p.substrate_cells}

feed_pos = ${p.feed_pos}
feed_R   = ${p.feed_R}

SimBox = np.array([${p.SimBox_x}, ${p.SimBox_y}, ${p.SimBox_z}])

f0 = ${p.f0}e9
fc = ${p.fc}e9

# --- FDTD Setup ---
FDTD = openEMS(NrTS=${p.NrTS}, EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['MUR', 'MUR', 'MUR', 'MUR', 'MUR', 'MUR'])

CSX = ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(1e-3)
mesh_res = C0/(f0+fc)/1e-3/20

# --- Geometry ---
mesh.AddLine('x', [-SimBox[0]/2, SimBox[0]/2])
mesh.AddLine('y', [-SimBox[1]/2, SimBox[1]/2])
mesh.AddLine('z', [-SimBox[2]/3, SimBox[2]*2/3])

# Patch
patch = CSX.AddMetal('patch')
start = [-patch_width/2, -patch_length/2, substrate_thickness]
stop  = [ patch_width/2,  patch_length/2, substrate_thickness]
patch.AddBox(priority=10, start=start, stop=stop)
FDTD.AddEdges2Grid(dirs='xy', properties=patch, metal_edge_res=mesh_res/2)

# Substrate
substrate = CSX.AddMaterial('substrate', epsilon=substrate_epsR, kappa=substrate_kappa)
start = [-substrate_width/2, -substrate_length/2, 0]
stop  = [ substrate_width/2,  substrate_length/2, substrate_thickness]
substrate.AddBox(priority=0, start=start, stop=stop)
mesh.AddLine('z', np.linspace(0, substrate_thickness, substrate_cells+1))

# Ground
gnd = CSX.AddMetal('gnd')
start = [-substrate_width/2, -substrate_length/2, 0]
stop  = [ substrate_width/2,  substrate_length/2, 0]
gnd.AddBox(start, stop, priority=10)
FDTD.AddEdges2Grid(dirs='xy', properties=gnd)

# Feed port
start = [feed_pos, 0, 0]
stop  = [feed_pos, 0, substrate_thickness]
port = FDTD.AddLumpedPort(1, feed_R, start, stop, 'z', 1.0, priority=5, edges2grid='xy')

mesh.SmoothMeshLines('all', mesh_res, 1.4)
nf2ff = FDTD.CreateNF2FFBox()

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, verbose=3, cleanup=True)

# --- Post-processing ---
f = np.linspace(max(1e9, f0-fc), f0+fc, 401)
port.CalcPort(Sim_Path, f)
s11 = port.uf_ref / port.uf_inc
s11_dB = 20.0*np.log10(np.abs(s11))

figure()
plot(f/1e9, s11_dB, 'k-', linewidth=2, label='$S_{11}$')
grid(); legend()
ylabel('S-Parameter (dB)'); xlabel('Frequency (GHz)')
title('Rectangular Patch Antenna — S11')

idx = np.where((s11_dB < -10) & (s11_dB == np.min(s11_dB)))[0]
if not len(idx) == 1:
    print('No resonance found for far-field calculation')
else:
    f_res = f[idx[0]]
    theta = np.arange(-180.0, 180.0, 2.0)
    phi   = [0., 90.]
    nf2ff_res = nf2ff.CalcNF2FF(Sim_Path, f_res, theta, phi, center=[0,0,1e-3])
    figure()
    E_norm = 20.0*np.log10(nf2ff_res.E_norm[0]/np.max(nf2ff_res.E_norm[0])) + nf2ff_res.Dmax[0]
    plot(theta, np.squeeze(E_norm[:,0]), 'k-', linewidth=2, label='xz-plane')
    plot(theta, np.squeeze(E_norm[:,1]), 'r--', linewidth=2, label='yz-plane')
    grid(); legend()
    ylabel('Directivity (dBi)'); xlabel('Theta (deg)')
    title('Far-field at {:.3f} GHz'.format(f_res/1e9))

Zin = port.uf_tot / port.if_tot
figure()
plot(f/1e9, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re\\{Z_{in}\\}$')
plot(f/1e9, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im\\{Z_{in}\\}$')
grid(); legend()
ylabel('Zin (Ohm)'); xlabel('Frequency (GHz)')
title('Input Impedance')
show()
`;
}

function genHelical(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Helical Antenna
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *

from CSXCAD import CSXCAD
from openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Helical_Ant')
post_proc_only = False
unit = 1e-3

f0 = ${p.f0}e9
lambda0 = round(C0/f0/unit)
fc = ${p.fc}e9

Helix_radius   = ${p.Helix_radius}
Helix_turns    = ${p.Helix_turns}
Helix_pitch    = ${p.Helix_pitch}
Helix_mesh_res = ${p.Helix_mesh_res}

gnd_radius = lambda0/2 * ${p.gnd_radius_factor}

feed_heigth = ${p.feed_heigth}
feed_R      = ${p.feed_R}

SimBox = np.array([1, 1, 1.5]) * ${p.SimBox_factor} * lambda0

# --- FDTD Setup ---
FDTD = openEMS(EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['MUR', 'MUR', 'MUR', 'MUR', 'MUR', 'PML_8'])

CSX = CSXCAD.ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit)
max_res = np.floor(C0 / (f0+fc) / unit / 20)

# --- Mesh ---
mesh.AddLine('x', [-Helix_radius, 0, Helix_radius])
mesh.SmoothMeshLines('x', Helix_mesh_res)
mesh.AddLine('x', [-SimBox[0]/2-gnd_radius, SimBox[0]/2+gnd_radius])
mesh.SmoothMeshLines('x', max_res, ratio=1.4)
mesh.SetLines('y', mesh.GetLines('x'))
mesh.AddLine('z', [0, feed_heigth, Helix_turns*Helix_pitch+feed_heigth])
mesh.SmoothMeshLines('z', Helix_mesh_res)
mesh.AddLine('z', [-SimBox[2]/2, max(mesh.GetLines('z'))+SimBox[2]/2])
mesh.SmoothMeshLines('z', max_res, ratio=1.4)

# --- Geometry ---
helix_metal = CSX.AddMetal('helix')
ang = np.linspace(0, 2*np.pi, 21)
coil_x = Helix_radius*np.cos(ang)
coil_y = Helix_radius*np.sin(ang)
coil_z = ang/2/np.pi*Helix_pitch

Helix_x = np.array([])
Helix_y = np.array([])
Helix_z = np.array([])
zpos = feed_heigth
for n in range(Helix_turns-1):
    Helix_x = np.r_[Helix_x, coil_x]
    Helix_y = np.r_[Helix_y, coil_y]
    Helix_z = np.r_[Helix_z, coil_z + zpos]
    zpos += Helix_pitch

helix_metal.AddCurve(np.array([Helix_x, Helix_y, Helix_z]))

# Ground
gnd = CSX.AddMetal('gnd')
gnd.AddCylinder([0,0,-0.1], [0,0,0.1], radius=gnd_radius)

# Feed port
port = FDTD.AddLumpedPort(1, feed_R, [Helix_radius,0,0], [Helix_radius,0,feed_heigth], 'z', 1.0, priority=5)

nf2ff = FDTD.CreateNF2FFBox(opt_resolution=[lambda0/15]*3)

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, cleanup=True)

# --- Post-processing ---
freq = np.linspace(f0-fc, f0+fc, 501)
port.CalcPort(Sim_Path, freq)
Zin = port.uf_tot / port.if_tot
s11 = port.uf_ref / port.uf_inc

figure()
plot(freq/1e6, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re(Z_{in})$')
plot(freq/1e6, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im(Z_{in})$')
grid(); legend(); title('Feed Point Impedance')
xlabel('Frequency (MHz)'); ylabel('Impedance (Ω)')

figure()
plot(freq/1e6, 20*np.log10(np.abs(s11)), 'k-', linewidth=2)
grid(); title('Reflection Coefficient $S_{11}$')
xlabel('Frequency (MHz)'); ylabel('|S11| (dB)')

# Far-field
theta = np.arange(0., 180., 1.)
phi   = np.arange(-180, 180, 2)
print('Calculating 3D far field...')
nf2ff_res = nf2ff.CalcNF2FF(Sim_Path, f0, theta, phi, read_cached=True, verbose=True)

Dmax_dB = 10*np.log10(nf2ff_res.Dmax[0])
E_norm = 20.0*np.log10(nf2ff_res.E_norm[0]/np.max(nf2ff_res.E_norm[0])) + Dmax_dB
E_CPRH = 20.0*np.log10(np.abs(nf2ff_res.E_cprh[0])/np.max(nf2ff_res.E_norm[0])) + Dmax_dB
E_CPLH = 20.0*np.log10(np.abs(nf2ff_res.E_cplh[0])/np.max(nf2ff_res.E_norm[0])) + Dmax_dB

print('Directivity: Dmax = {:.1f} dBi'.format(Dmax_dB))
print('Efficiency: {:.1f} %'.format(100*nf2ff_res.Prad[0]/np.interp(f0, freq, port.P_acc)))

figure()
plot(theta, E_norm[:,phi==0], 'k-', linewidth=2, label='$|E|$')
plot(theta, E_CPRH[:,phi==0], 'g--', linewidth=2, label='$|E_{CPRH}|$')
plot(theta, E_CPLH[:,phi==0], 'r-.', linewidth=2, label='$|E_{CPLH}|$')
grid(); legend()
xlabel('Theta (deg)'); ylabel('Directivity (dBi)')
title('Far-field at {:.3f} GHz'.format(f0/1e9))
show()
`;
}

function genBentPatch(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Bent Patch Antenna (Cylindrical Mesh)
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *
from mpl_toolkits.mplot3d import Axes3D

from CSXCAD import CSXCAD
from openEMS.openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Bent_Patch')
post_proc_only = False
unit = 1e-3

f0 = ${p.f0}e9
lambda0 = round(C0/f0/unit)
fc = ${p.fc}e9

patch_width     = ${p.patch_width}
patch_radius    = ${p.patch_radius}
patch_length    = ${p.patch_length}

substrate_epsR      = ${p.substrate_epsR}
substrate_kappa     = 1e-3 * 2*np.pi*2.45e9 * EPS0*${p.substrate_epsR}
substrate_width     = ${p.substrate_width}
substrate_length    = ${p.substrate_length}
substrate_thickness = ${p.substrate_thickness}
substrate_cells     = ${p.substrate_cells}

feed_pos   = ${p.feed_pos}
feed_width = 2
feed_R     = ${p.feed_R}

SimBox_rad    = 2*100
SimBox_height = 1.5*200

# --- FDTD Setup (cylindrical coords) ---
FDTD = openEMS(CoordSystem=1, EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
f0_sim = ${p.f0}e9
fc_sim = ${p.fc}e9
FDTD.SetGaussExcite(f0_sim, fc_sim)
FDTD.SetBoundaryCond(['MUR', 'MUR', 'MUR', 'MUR', 'MUR', 'MUR'])

CSX = CSXCAD.ContinuousStructure(CoordSystem=1)
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit)

# --- Cylindrical Geometry ---
patch_ang_width  = patch_width / (patch_radius + substrate_thickness)
substr_ang_width = substrate_width / patch_radius
feed_angle       = feed_pos / patch_radius

# Patch
patch = CSX.AddMetal('patch')
start = [patch_radius+substrate_thickness, -patch_ang_width/2, -patch_length/2]
stop  = [patch_radius+substrate_thickness,  patch_ang_width/2,  patch_length/2]
patch.AddBox(priority=10, start=start, stop=stop)
FDTD.AddEdges2Grid(dirs='all', properties=patch)

# Substrate
substrate = CSX.AddMaterial('substrate', epsilon=substrate_epsR, kappa=substrate_kappa)
start = [patch_radius,                     -substr_ang_width/2, -substrate_length/2]
stop  = [patch_radius+substrate_thickness,  substr_ang_width/2,  substrate_length/2]
substrate.AddBox(start=start, stop=stop)
FDTD.AddEdges2Grid(dirs='all', properties=substrate)

# Ground
gnd = CSX.AddMetal('gnd')
start = [patch_radius, -substr_ang_width/2, -substrate_length/2]
stop  = [patch_radius,  substr_ang_width/2,  substrate_length/2]
gnd.AddBox(priority=10, start=start, stop=stop)
FDTD.AddEdges2Grid(dirs='all', properties=gnd)

# Feed port
start = [patch_radius,                     feed_angle, 0]
stop  = [patch_radius+substrate_thickness, feed_angle, 0]
port = FDTD.AddLumpedPort(1, feed_R, start, stop, 'r', 1.0, priority=50, edges2grid='all')

# --- Mesh ---
mesh.AddLine('r', patch_radius + np.array([-20, SimBox_rad]))
mesh.AddLine('a', [-0.75*np.pi, 0.75*np.pi])
mesh.AddLine('z', [-SimBox_height/2, SimBox_height/2])
mesh.AddLine('r', patch_radius + np.linspace(0, substrate_thickness, substrate_cells))

max_res = C0 / (f0_sim+fc_sim) / unit / 20
max_ang = max_res / (SimBox_rad + patch_radius)
mesh.SmoothMeshLines(0, max_res, 1.4)
mesh.SmoothMeshLines(1, max_ang, 1.4)
mesh.SmoothMeshLines(2, max_res, 1.4)

nf2ff = FDTD.CreateNF2FFBox()

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, cleanup=True)

# --- Post-processing ---
f = np.linspace(max(1e9, f0_sim-fc_sim), f0_sim+fc_sim, 401)
port.CalcPort(Sim_Path, f)
Zin = port.uf_tot / port.if_tot
s11 = port.uf_ref / port.uf_inc
s11_dB = 20.0*np.log10(np.abs(s11))

figure()
plot(f/1e9, s11_dB); grid()
ylabel('S11 (dB)'); xlabel('Frequency (GHz)')
title('Bent Patch — S11')

figure()
plot(f/1e6, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re(Z_{in})$')
plot(f/1e6, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im(Z_{in})$')
grid(); legend(); title('Feed Point Impedance')
xlabel('Frequency (MHz)'); ylabel('Impedance (Ω)')

P_in = 0.5*np.real(port.uf_tot * np.conj(port.if_tot))

idx = np.where((s11_dB < -10) & (s11_dB == np.min(s11_dB)))[0]
if not len(idx) == 1:
    print('No resonance found for far-field calculation')
else:
    f_res = f[idx[0]]
    theta = np.arange(-180.0, 180.0, 2.0)
    nf2ff_res_phi0 = nf2ff.CalcNF2FF(Sim_Path, f_res, theta, 0,
        center=np.array([patch_radius+substrate_thickness, 0, 0])*unit, read_cached=True, outfile='nf2ff_xz.h5')

    figure(figsize=(15, 7))
    ax = subplot(121, polar=True)
    E_norm = 20.0*np.log10(nf2ff_res_phi0.E_norm/np.max(nf2ff_res_phi0.E_norm)) + nf2ff_res_phi0.Dmax
    ax.plot(np.deg2rad(theta), 10**(np.squeeze(E_norm)/20), linewidth=2, label='xz-plane')
    ax.grid(True); ax.set_xlabel('theta (deg)')
    ax.set_theta_zero_location('N'); ax.set_theta_direction(-1); ax.legend(loc=3)

    phi = theta
    nf2ff_res_theta90 = nf2ff.CalcNF2FF(Sim_Path, f_res, 90, phi,
        center=np.array([patch_radius+substrate_thickness, 0, 0])*unit, read_cached=True, outfile='nf2ff_xy.h5')

    ax = subplot(122, polar=True)
    E_norm = 20.0*np.log10(nf2ff_res_theta90.E_norm/np.max(nf2ff_res_theta90.E_norm)) + nf2ff_res_theta90.Dmax
    ax.plot(np.deg2rad(phi), 10**(np.squeeze(E_norm)/20), linewidth=2, label='xy-plane')
    ax.grid(True); ax.set_xlabel('phi (deg)')
    suptitle('Bent Patch Antenna — {:.3f} GHz'.format(f_res/1e9), fontsize=14)
    ax.legend(loc=3)

    print('Directivity: Dmax = {:.1f} dBi'.format(10*np.log10(nf2ff_res_theta90.Dmax[0])))
    print('Efficiency: {:.1f} %'.format(100*nf2ff_res_theta90.Prad[0]/np.real(P_in[idx[0]])))

show()
`;
}

function genVivaldi(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Vivaldi (Tapered Slot) Antenna
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *

from CSXCAD  import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Vivaldi_Ant')
post_proc_only = False

unit = 1e-3

substrate_width     = ${p.substrate_width}
substrate_length    = ${p.substrate_length}
substrate_epsR      = ${p.substrate_epsR}
substrate_thickness = ${p.substrate_thickness}
substrate_kappa     = 1e-3 * 2*np.pi*5e9 * EPS0*substrate_epsR
substrate_cells     = ${p.substrate_cells}

slot_width    = ${p.slot_width}
taper_length  = ${p.taper_length}
opening_rate  = ${p.opening_rate}
cavity_radius = ${p.cavity_radius}

feed_R = ${p.feed_R}

f0 = ${p.f0}e9
fc = ${p.fc}e9

NrTS = ${p.NrTS}

# --- FDTD Setup ---
FDTD = openEMS(NrTS=NrTS, EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['MUR', 'MUR', 'MUR', 'MUR', 'MUR', 'MUR'])

CSX = ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit)
mesh_res = C0/(f0+fc)/unit/20

lambda_min = C0/(f0+fc)
SimBox = np.array([substrate_width*3, substrate_length*3, lambda_min/unit*2])

# --- Mesh ---
mesh.AddLine('x', [-SimBox[0]/2, SimBox[0]/2])
mesh.AddLine('y', [-SimBox[1]/2, SimBox[1]/2])
mesh.AddLine('z', [-SimBox[2]/2, SimBox[2]/2])

# --- Vivaldi Taper Profile ---
# Exponential taper: y(x) = slot_width/2 * exp(opening_rate * x)
n_pts = 100
taper_x = np.linspace(0, taper_length, n_pts)
taper_y_upper = (slot_width/2) * np.exp(opening_rate * taper_x)
taper_y_lower = -(slot_width/2) * np.exp(opening_rate * taper_x)

# Clamp taper to substrate boundary
max_opening = substrate_width / 2 - 2
taper_y_upper = np.minimum(taper_y_upper, max_opening)
taper_y_lower = np.maximum(taper_y_lower, -max_opening)

# --- Create top metallization ---
top_metal = CSX.AddMetal('top_metal')

# Upper arm: polygon from taper upper edge to substrate top edge
upper_poly_x = np.r_[-substrate_length/2, -substrate_length/2, -substrate_length/2 + cavity_radius, taper_x - substrate_length/2 + cavity_radius + 5, substrate_length/2, substrate_length/2]
upper_poly_y = np.r_[substrate_width/2, slot_width/2, slot_width/2, taper_y_upper, max_opening, substrate_width/2]

# Trim to correct length
upper_poly_x = np.r_[-substrate_length/2, taper_x + (-substrate_length/2 + cavity_radius*2), substrate_length/2, substrate_length/2, -substrate_length/2]
upper_poly_y = np.r_[slot_width/2, taper_y_upper, max_opening, substrate_width/2, substrate_width/2]

pts_upper = np.array([upper_poly_x, upper_poly_y])
top_metal.AddLinPoly(priority=10, points=pts_upper, norm_dir='z',
                     elevation=substrate_thickness, length=0)

# Lower arm
lower_poly_x = np.r_[-substrate_length/2, taper_x + (-substrate_length/2 + cavity_radius*2), substrate_length/2, substrate_length/2, -substrate_length/2]
lower_poly_y = np.r_[-slot_width/2, taper_y_lower, -max_opening, -substrate_width/2, -substrate_width/2]

pts_lower = np.array([lower_poly_x, lower_poly_y])
top_metal.AddLinPoly(priority=10, points=pts_lower, norm_dir='z',
                     elevation=substrate_thickness, length=0)

# Substrate
substrate = CSX.AddMaterial('substrate', epsilon=substrate_epsR, kappa=substrate_kappa)
start = [-substrate_length/2, -substrate_width/2, 0]
stop  = [ substrate_length/2,  substrate_width/2, substrate_thickness]
substrate.AddBox(priority=0, start=start, stop=stop)
mesh.AddLine('z', np.linspace(0, substrate_thickness, substrate_cells+1))

# Ground plane (bottom metallization, full)
gnd = CSX.AddMetal('gnd')
start = [-substrate_length/2, -substrate_width/2, 0]
stop  = [ substrate_length/2,  substrate_width/2, 0]
gnd.AddBox(start, stop, priority=10)

# Feed port (across the slot at the narrow end)
start = [-substrate_length/2 + cavity_radius, -slot_width/2, substrate_thickness]
stop  = [-substrate_length/2 + cavity_radius,  slot_width/2, substrate_thickness]
port = FDTD.AddLumpedPort(1, feed_R, start, stop, 'y', 1.0, priority=50, edges2grid='xy')

# Add mesh lines for taper detail
mesh.AddLine('y', np.linspace(-substrate_width/2, substrate_width/2, 30))
mesh.AddLine('x', np.linspace(-substrate_length/2, substrate_length/2, 40))

FDTD.AddEdges2Grid(dirs='xy', properties=top_metal)
FDTD.AddEdges2Grid(dirs='xy', properties=gnd)

mesh.SmoothMeshLines('all', mesh_res, 1.4)
nf2ff = FDTD.CreateNF2FFBox()

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, verbose=3, cleanup=True)

# --- Post-processing ---
f = np.linspace(max(1e9, f0-fc), f0+fc, 501)
port.CalcPort(Sim_Path, f)
s11 = port.uf_ref / port.uf_inc
s11_dB = 20.0*np.log10(np.abs(s11))

figure()
plot(f/1e9, s11_dB, 'k-', linewidth=2, label='$S_{11}$')
grid(); legend()
ylabel('S-Parameter (dB)'); xlabel('Frequency (GHz)')
title('Vivaldi Antenna — S11')

Zin = port.uf_tot / port.if_tot
figure()
plot(f/1e9, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re\\{Z_{in}\\}$')
plot(f/1e9, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im\\{Z_{in}\\}$')
grid(); legend()
ylabel('Zin (Ohm)'); xlabel('Frequency (GHz)')
title('Input Impedance')

# Far-field at center freq
theta = np.arange(-180.0, 180.0, 2.0)
phi = [0., 90.]
nf2ff_res = nf2ff.CalcNF2FF(Sim_Path, f0, theta, phi, center=[0,0,1e-3])
figure()
E_norm = 20.0*np.log10(nf2ff_res.E_norm[0]/np.max(nf2ff_res.E_norm[0])) + 10*np.log10(nf2ff_res.Dmax[0])
plot(theta, np.squeeze(E_norm[:,0]), 'k-', linewidth=2, label='E-plane')
plot(theta, np.squeeze(E_norm[:,1]), 'r--', linewidth=2, label='H-plane')
grid(); legend()
ylabel('Directivity (dBi)'); xlabel('Theta (deg)')
title('Far-field at {:.2f} GHz'.format(f0/1e9))
show()
`;
}

function genDipole(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Half-Wave Dipole Antenna
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *

from CSXCAD import CSXCAD
from openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Dipole_Ant')
post_proc_only = False
unit = 1e-3

f0 = ${p.f0}e9
fc = ${p.fc}e9
lambda0 = C0/f0/unit

dipole_length = ${p.dipole_length}
wire_radius   = ${p.wire_radius}
feed_R        = ${p.feed_R}
gap_width     = ${p.gap_width}

SimBox = np.array([1, 1, 1.5]) * ${p.SimBox_factor} * lambda0

# --- FDTD Setup ---
FDTD = openEMS(NrTS=${p.NrTS}, EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['MUR', 'MUR', 'MUR', 'MUR', 'MUR', 'MUR'])

CSX = CSXCAD.ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit)
max_res = np.floor(C0 / (f0+fc) / unit / 20)

# --- Mesh ---
mesh.AddLine('x', [-SimBox[0]/2, SimBox[0]/2])
mesh.AddLine('y', [-SimBox[1]/2, SimBox[1]/2])
mesh.AddLine('z', [-SimBox[2]/2, SimBox[2]/2])

# Finer mesh near dipole
mesh.AddLine('x', [-wire_radius*2, 0, wire_radius*2])
mesh.AddLine('y', [-wire_radius*2, 0, wire_radius*2])
mesh.AddLine('z', np.linspace(-dipole_length/2, dipole_length/2, 20))

# --- Geometry ---
dipole = CSX.AddMetal('dipole')

# Upper arm
dipole.AddCylinder([0, 0, gap_width/2], [0, 0, dipole_length/2], radius=wire_radius, priority=10)
# Lower arm
dipole.AddCylinder([0, 0, -gap_width/2], [0, 0, -dipole_length/2], radius=wire_radius, priority=10)

# Feed port across gap
port = FDTD.AddLumpedPort(1, feed_R, [0,0,-gap_width/2], [0,0,gap_width/2], 'z', 1.0, priority=50, edges2grid='all')

mesh.SmoothMeshLines('all', max_res, 1.4)
nf2ff = FDTD.CreateNF2FFBox()

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, verbose=3, cleanup=True)

# --- Post-processing ---
freq = np.linspace(max(1e9, f0-fc), f0+fc, 501)
port.CalcPort(Sim_Path, freq)
s11 = port.uf_ref / port.uf_inc
Zin = port.uf_tot / port.if_tot

figure()
plot(freq/1e9, 20*np.log10(np.abs(s11)), 'k-', linewidth=2)
grid(); ylabel('S11 (dB)'); xlabel('Frequency (GHz)')
title('Half-Wave Dipole — S11')

figure()
plot(freq/1e9, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re(Z_{in})$')
plot(freq/1e9, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im(Z_{in})$')
grid(); legend(); ylabel('Impedance (Ω)'); xlabel('Frequency (GHz)')
title('Input Impedance')

# Far-field
theta = np.arange(-180., 180., 2.)
phi = [0., 90.]
nf2ff_res = nf2ff.CalcNF2FF(Sim_Path, f0, theta, phi, verbose=True)
Dmax_dB = 10*np.log10(nf2ff_res.Dmax[0])
E_norm = 20.0*np.log10(nf2ff_res.E_norm[0]/np.max(nf2ff_res.E_norm[0])) + Dmax_dB
figure()
plot(theta, np.squeeze(E_norm[:,0]), 'k-', linewidth=2, label='E-plane')
plot(theta, np.squeeze(E_norm[:,1]), 'r--', linewidth=2, label='H-plane')
grid(); legend()
ylabel('Directivity (dBi)'); xlabel('Theta (deg)')
title('Dipole Far-field — Dmax={:.1f} dBi'.format(Dmax_dB))
show()
`;
}

function genMonopole(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Quarter-Wave Monopole Antenna
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *

from CSXCAD import CSXCAD
from openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Monopole_Ant')
post_proc_only = False
unit = 1e-3

f0 = ${p.f0}e9
fc = ${p.fc}e9
lambda0 = C0/f0/unit

monopole_length = ${p.monopole_length}
wire_radius     = ${p.wire_radius}
gnd_size        = ${p.gnd_size}
feed_R          = ${p.feed_R}

SimBox = np.array([1, 1, 1.5]) * ${p.SimBox_factor} * lambda0

# --- FDTD Setup ---
FDTD = openEMS(NrTS=${p.NrTS}, EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['MUR', 'MUR', 'MUR', 'MUR', 'MUR', 'MUR'])

CSX = CSXCAD.ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit)
max_res = np.floor(C0 / (f0+fc) / unit / 20)

# --- Mesh ---
mesh.AddLine('x', [-SimBox[0]/2, SimBox[0]/2])
mesh.AddLine('y', [-SimBox[1]/2, SimBox[1]/2])
mesh.AddLine('z', [-SimBox[2]/3, SimBox[2]*2/3])
mesh.AddLine('z', np.linspace(0, monopole_length, 15))

# --- Geometry ---
# Ground plane
gnd = CSX.AddMetal('gnd')
start = [-gnd_size/2, -gnd_size/2, 0]
stop  = [ gnd_size/2,  gnd_size/2, 0]
gnd.AddBox(start, stop, priority=10)
FDTD.AddEdges2Grid(dirs='xy', properties=gnd)

# Monopole wire
mono = CSX.AddMetal('monopole')
mono.AddCylinder([0, 0, 0], [0, 0, monopole_length], radius=wire_radius, priority=10)

# Feed port
port = FDTD.AddLumpedPort(1, feed_R, [0,0,0], [0,0,wire_radius*4], 'z', 1.0, priority=50, edges2grid='all')

mesh.SmoothMeshLines('all', max_res, 1.4)
nf2ff = FDTD.CreateNF2FFBox()

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, verbose=3, cleanup=True)

# --- Post-processing ---
freq = np.linspace(max(1e9, f0-fc), f0+fc, 501)
port.CalcPort(Sim_Path, freq)
s11 = port.uf_ref / port.uf_inc
Zin = port.uf_tot / port.if_tot

figure()
plot(freq/1e9, 20*np.log10(np.abs(s11)), 'k-', linewidth=2)
grid(); ylabel('S11 (dB)'); xlabel('Frequency (GHz)')
title('Quarter-Wave Monopole — S11')

figure()
plot(freq/1e9, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re(Z_{in})$')
plot(freq/1e9, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im(Z_{in})$')
grid(); legend(); ylabel('Impedance (Ω)'); xlabel('Frequency (GHz)')
title('Input Impedance')

theta = np.arange(-180., 180., 2.)
phi = [0., 90.]
nf2ff_res = nf2ff.CalcNF2FF(Sim_Path, f0, theta, phi, verbose=True)
Dmax_dB = 10*np.log10(nf2ff_res.Dmax[0])
E_norm = 20.0*np.log10(nf2ff_res.E_norm[0]/np.max(nf2ff_res.E_norm[0])) + Dmax_dB
figure()
plot(theta, np.squeeze(E_norm[:,0]), 'k-', linewidth=2, label='E-plane')
plot(theta, np.squeeze(E_norm[:,1]), 'r--', linewidth=2, label='H-plane')
grid(); legend()
ylabel('Directivity (dBi)'); xlabel('Theta (deg)')
title('Monopole Far-field — Dmax={:.1f} dBi'.format(Dmax_dB))
show()
`;
}

function genBowtie(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Bowtie Antenna
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *

from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Bowtie_Ant')
post_proc_only = False
unit = 1e-3

f0 = ${p.f0}e9
fc = ${p.fc}e9

arm_length  = ${p.arm_length}
flare_angle = ${p.flare_angle}
gap_width   = ${p.gap_width}
feed_R      = ${p.feed_R}

substrate_epsR      = ${p.substrate_epsR}
substrate_thickness = ${p.substrate_thickness}
substrate_cells     = ${p.substrate_cells}

# Calculate bowtie dimensions
half_angle = np.deg2rad(flare_angle / 2)
arm_half_width = arm_length * np.tan(half_angle)

substrate_width  = 2 * arm_length + 10
substrate_length = 2 * arm_half_width + 10

lambda_min = C0 / (f0+fc) / unit
SimBox = np.array([substrate_width*3, substrate_length*3, lambda_min*2])

# --- FDTD Setup ---
FDTD = openEMS(NrTS=${p.NrTS}, EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['MUR', 'MUR', 'MUR', 'MUR', 'MUR', 'MUR'])

CSX = ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit)
mesh_res = C0/(f0+fc)/unit/20

# --- Mesh ---
mesh.AddLine('x', [-SimBox[0]/2, SimBox[0]/2])
mesh.AddLine('y', [-SimBox[1]/2, SimBox[1]/2])
mesh.AddLine('z', [-SimBox[2]/2, SimBox[2]/2])

# --- Bowtie Geometry ---
bowtie = CSX.AddMetal('bowtie')

# Right arm (triangle pointing +x)
pts_right = np.array([
    [gap_width/2, gap_width/2, arm_length + gap_width/2],
    [ arm_half_width, -arm_half_width, 0]
])
bowtie.AddLinPoly(priority=10, points=pts_right, norm_dir='z',
                  elevation=substrate_thickness, length=0)

# Left arm (triangle pointing -x)
pts_left = np.array([
    [-gap_width/2, -gap_width/2, -(arm_length + gap_width/2)],
    [ arm_half_width, -arm_half_width, 0]
])
bowtie.AddLinPoly(priority=10, points=pts_left, norm_dir='z',
                  elevation=substrate_thickness, length=0)

# Substrate
substrate = CSX.AddMaterial('substrate', epsilon=substrate_epsR)
start = [-substrate_width/2, -substrate_length/2, 0]
stop  = [ substrate_width/2,  substrate_length/2, substrate_thickness]
substrate.AddBox(priority=0, start=start, stop=stop)
mesh.AddLine('z', np.linspace(0, substrate_thickness, substrate_cells+1))

# Ground
gnd = CSX.AddMetal('gnd')
start = [-substrate_width/2, -substrate_length/2, 0]
stop  = [ substrate_width/2,  substrate_length/2, 0]
gnd.AddBox(start, stop, priority=10)

FDTD.AddEdges2Grid(dirs='xy', properties=bowtie, metal_edge_res=mesh_res/2)
FDTD.AddEdges2Grid(dirs='xy', properties=gnd)

# Feed port
port = FDTD.AddLumpedPort(1, feed_R, [-gap_width/2, 0, substrate_thickness],
                          [gap_width/2, 0, substrate_thickness], 'x', 1.0, priority=50, edges2grid='xy')

mesh.SmoothMeshLines('all', mesh_res, 1.4)
nf2ff = FDTD.CreateNF2FFBox()

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, verbose=3, cleanup=True)

# --- Post-processing ---
freq = np.linspace(max(1e9, f0-fc), f0+fc, 501)
port.CalcPort(Sim_Path, freq)
s11 = port.uf_ref / port.uf_inc
s11_dB = 20*np.log10(np.abs(s11))
Zin = port.uf_tot / port.if_tot

figure()
plot(freq/1e9, s11_dB, 'k-', linewidth=2)
grid(); ylabel('S11 (dB)'); xlabel('Frequency (GHz)')
title('Bowtie Antenna — S11')

figure()
plot(freq/1e9, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re(Z_{in})$')
plot(freq/1e9, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im(Z_{in})$')
grid(); legend()
ylabel('Impedance (Ω)'); xlabel('Frequency (GHz)')
title('Input Impedance')

theta = np.arange(-180., 180., 2.)
phi = [0., 90.]
nf2ff_res = nf2ff.CalcNF2FF(Sim_Path, f0, theta, phi, verbose=True)
Dmax_dB = 10*np.log10(nf2ff_res.Dmax[0])
E_norm = 20.0*np.log10(nf2ff_res.E_norm[0]/np.max(nf2ff_res.E_norm[0])) + Dmax_dB
figure()
plot(theta, np.squeeze(E_norm[:,0]), 'k-', linewidth=2, label='E-plane')
plot(theta, np.squeeze(E_norm[:,1]), 'r--', linewidth=2, label='H-plane')
grid(); legend()
ylabel('Directivity (dBi)'); xlabel('Theta (deg)')
title('Bowtie Far-field — Dmax={:.1f} dBi'.format(Dmax_dB))
show()
`;
}

function genHorn(p) {
  return `#!/usr/bin/env python3
\"\"\"OpenEMS Simulation: Pyramidal Horn Antenna
Generated by Antenna Simulation Studio
\"\"\"
import os, tempfile
import numpy as np
from pylab import *

from CSXCAD import CSXCAD
from openEMS import openEMS
from openEMS.physical_constants import *

# --- Parameters ---
Sim_Path = os.path.join(tempfile.gettempdir(), 'Horn_Ant')
post_proc_only = False
unit = 1e-3

f0 = ${p.f0}e9
fc = ${p.fc}e9

wg_width  = ${p.wg_width}   # waveguide width (a)
wg_height = ${p.wg_height}  # waveguide height (b)
wg_length = ${p.wg_length}

horn_width  = ${p.horn_width}
horn_height = ${p.horn_height}
horn_length = ${p.horn_length}

lambda_min = C0/(f0+fc)/unit
SimBox = np.array([horn_width*4, horn_height*4, (wg_length+horn_length)*3])

# --- FDTD Setup ---
FDTD = openEMS(NrTS=${p.NrTS}, EndCriteria=${Math.pow(10, p.EndCriteria / 10).toExponential(1)})
FDTD.SetGaussExcite(f0, fc)
FDTD.SetBoundaryCond(['PML_8', 'PML_8', 'PML_8', 'PML_8', 'PML_8', 'PML_8'])

CSX = CSXCAD.ContinuousStructure()
FDTD.SetCSX(CSX)
mesh = CSX.GetGrid()
mesh.SetDeltaUnit(unit)
max_res = np.floor(C0 / (f0+fc) / unit / 20)

# --- Mesh ---
mesh.AddLine('x', [-SimBox[0]/2, SimBox[0]/2])
mesh.AddLine('y', [-SimBox[1]/2, SimBox[1]/2])
mesh.AddLine('z', [-wg_length - 10, horn_length + SimBox[2]/3])

# --- Geometry ---
horn_metal = CSX.AddMetal('horn')

# Waveguide section (box with hollow interior)
# We create 4 walls for the waveguide
wall_thick = 2  # mm

# Top wall
horn_metal.AddBox(priority=10,
    start=[-wg_width/2 - wall_thick, -wg_height/2 - wall_thick, -wg_length],
    stop =[ wg_width/2 + wall_thick,  wg_height/2 + wall_thick, -wg_length + wall_thick])

# Create waveguide walls
# Bottom
horn_metal.AddBox(priority=10,
    start=[-wg_width/2 - wall_thick, -wg_height/2 - wall_thick, -wg_length],
    stop =[ wg_width/2 + wall_thick, -wg_height/2, 0])
# Top
horn_metal.AddBox(priority=10,
    start=[-wg_width/2 - wall_thick, wg_height/2, -wg_length],
    stop =[ wg_width/2 + wall_thick, wg_height/2 + wall_thick, 0])
# Left
horn_metal.AddBox(priority=10,
    start=[-wg_width/2 - wall_thick, -wg_height/2, -wg_length],
    stop =[-wg_width/2, wg_height/2, 0])
# Right
horn_metal.AddBox(priority=10,
    start=[wg_width/2, -wg_height/2, -wg_length],
    stop =[wg_width/2 + wall_thick, wg_height/2, 0])

# Horn flare walls using linear polygons
# E-plane walls (top & bottom flare)
n_flare = 20
z_flare = np.linspace(0, horn_length, n_flare)

# Bottom flare
for i in range(n_flare - 1):
    z0, z1 = z_flare[i], z_flare[i+1]
    y0 = -wg_height/2 - (horn_height/2 - wg_height/2) * z0/horn_length
    y1 = -wg_height/2 - (horn_height/2 - wg_height/2) * z1/horn_length
    x0 = wg_width/2 + (horn_width/2 - wg_width/2) * z0/horn_length
    x1 = wg_width/2 + (horn_width/2 - wg_width/2) * z1/horn_length
    # bottom wall segment
    horn_metal.AddBox(priority=10,
        start=[-x0, y0 - wall_thick, z0],
        stop =[ x0, y0, z1])
    # top wall segment
    horn_metal.AddBox(priority=10,
        start=[-x0, -y0, z0],
        stop =[ x0, -y0 + wall_thick, z1])
    # left wall segment
    horn_metal.AddBox(priority=10,
        start=[-x0 - wall_thick, y0, z0],
        stop =[-x0, -y0, z1])
    # right wall segment
    horn_metal.AddBox(priority=10,
        start=[x0, y0, z0],
        stop =[x0 + wall_thick, -y0, z1])

FDTD.AddEdges2Grid(dirs='all', properties=horn_metal)

# Waveguide port (TE10 mode excitation)
port = FDTD.AddRectWaveGuidePort(0, 1,
    start=[-wg_width/2, -wg_height/2, -wg_length + wall_thick + 2],
    stop =[ wg_width/2,  wg_height/2, -wg_length + wall_thick + 2],
    p_dir='z', a=wg_width*unit, b=wg_height*unit, mode_name='TE10', priority=50)

mesh.SmoothMeshLines('all', max_res, 1.4)
nf2ff = FDTD.CreateNF2FFBox()

# --- Run ---
if not post_proc_only:
    FDTD.Run(Sim_Path, verbose=3, cleanup=True)

# --- Post-processing ---
freq = np.linspace(max(1e9, f0-fc), f0+fc, 501)
port.CalcPort(Sim_Path, freq)
s11 = port.uf_ref / port.uf_inc
Zin = port.uf_tot / port.if_tot

figure()
plot(freq/1e9, 20*np.log10(np.abs(s11)), 'k-', linewidth=2)
grid(); ylabel('S11 (dB)'); xlabel('Frequency (GHz)')
title('Pyramidal Horn — S11')

figure()
plot(freq/1e9, np.real(Zin), 'k-', linewidth=2, label=r'$\\Re(Z_{in})$')
plot(freq/1e9, np.imag(Zin), 'r--', linewidth=2, label=r'$\\Im(Z_{in})$')
grid(); legend()
ylabel('Impedance (Ω)'); xlabel('Frequency (GHz)')
title('Input Impedance')

theta = np.arange(-180., 180., 2.)
phi = [0., 90.]
nf2ff_res = nf2ff.CalcNF2FF(Sim_Path, f0, theta, phi, verbose=True)
Dmax_dB = 10*np.log10(nf2ff_res.Dmax[0])
E_norm = 20.0*np.log10(nf2ff_res.E_norm[0]/np.max(nf2ff_res.E_norm[0])) + Dmax_dB
figure()
plot(theta, np.squeeze(E_norm[:,0]), 'k-', linewidth=2, label='E-plane')
plot(theta, np.squeeze(E_norm[:,1]), 'r--', linewidth=2, label='H-plane')
grid(); legend()
ylabel('Directivity (dBi)'); xlabel('Theta (deg)')
title('Horn Far-field — Dmax={:.1f} dBi'.format(Dmax_dB))
show()
`;
}

const generators = {
  patch: genPatch,
  helical: genHelical,
  bent_patch: genBentPatch,
  vivaldi: genVivaldi,
  dipole: genDipole,
  monopole: genMonopole,
  bowtie: genBowtie,
  horn: genHorn,
};

// --- Antenna shape preview SVGs ---
function AntennaPreview({ type, params }) {
  const w = 240, h = 160;
  const cx = w/2, cy = h/2;

  if (type === "patch") {
    const pw = 60, pl = 40;
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <rect x={cx-45} y={cy-35} width={90} height={70} fill="#1a3a2a" stroke="#2d5a3d" strokeWidth="1" rx="2"/>
        <rect x={cx-pw/2} y={cy-pl/2} width={pw} height={pl} fill="#d4a04a" stroke="#b8862d" strokeWidth="1"/>
        <circle cx={cx + (params.feed_pos/32)*30} cy={cy} r={3} fill="#ff4444" stroke="#cc0000" strokeWidth="1"/>
        <line x1={cx + (params.feed_pos/32)*30} y1={cy} x2={cx + (params.feed_pos/32)*30} y2={cy+35} stroke="#ff4444" strokeWidth="1.5" strokeDasharray="3,2"/>
      </svg>
    );
  }
  if (type === "helical") {
    const turns = Math.min(params.Helix_turns, 8);
    const pts = [];
    for (let i = 0; i <= turns * 20; i++) {
      const t = i / 20;
      const a = t * 2 * Math.PI;
      const x = cx + 25 * Math.cos(a);
      const y = 20 + (h - 40) * (1 - t / turns);
      pts.push(`${x},${y}`);
    }
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <rect x={cx-40} y={h-20} width={80} height={4} fill="#d4a04a" rx="1"/>
        <polyline points={pts.join(' ')} fill="none" stroke="#d4a04a" strokeWidth="2"/>
        <circle cx={cx+25} cy={h-20} r={3} fill="#ff4444"/>
      </svg>
    );
  }
  if (type === "bent_patch") {
    const r = 60;
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <path d={`M ${cx-50} ${cy+30} Q ${cx} ${cy-40} ${cx+50} ${cy+30}`} fill="none" stroke="#2d5a3d" strokeWidth="8"/>
        <path d={`M ${cx-35} ${cy+20} Q ${cx} ${cy-25} ${cx+35} ${cy+20}`} fill="none" stroke="#d4a04a" strokeWidth="4"/>
        <circle cx={cx-10} cy={cy+10} r={3} fill="#ff4444"/>
      </svg>
    );
  }
  if (type === "vivaldi") {
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <rect x={30} y={20} width={180} height={120} fill="#1a3a2a" stroke="#2d5a3d" strokeWidth="1" rx="2"/>
        <path d={`M 50 ${cy-1} Q 100 ${cy-2} 140 ${cy-15} Q 170 ${cy-35} 200 ${cy-50}`} fill="none" stroke="#d4a04a" strokeWidth="2"/>
        <path d={`M 50 ${cy+1} Q 100 ${cy+2} 140 ${cy+15} Q 170 ${cy+35} 200 ${cy+50}`} fill="none" stroke="#d4a04a" strokeWidth="2"/>
        <circle cx={50} cy={cy} r={5} fill="none" stroke="#d4a04a" strokeWidth="1.5"/>
        <circle cx={50} cy={cy} r={3} fill="#ff4444"/>
      </svg>
    );
  }
  if (type === "dipole") {
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <line x1={cx} y1={20} x2={cx} y2={cy-5} stroke="#d4a04a" strokeWidth="3" strokeLinecap="round"/>
        <line x1={cx} y1={cy+5} x2={cx} y2={h-20} stroke="#d4a04a" strokeWidth="3" strokeLinecap="round"/>
        <rect x={cx-8} y={cy-5} width={16} height={10} fill="none" stroke="#ff4444" strokeWidth="1.5" rx="2"/>
        <circle cx={cx} cy={cy} r={2} fill="#ff4444"/>
      </svg>
    );
  }
  if (type === "monopole") {
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <rect x={30} y={cy+10} width={180} height={4} fill="#d4a04a" rx="1"/>
        <line x1={cx} y1={20} x2={cx} y2={cy+10} stroke="#d4a04a" strokeWidth="3" strokeLinecap="round"/>
        <circle cx={cx} cy={cy+10} r={3} fill="#ff4444"/>
      </svg>
    );
  }
  if (type === "bowtie") {
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <polygon points={`${cx+4},${cy-3} ${cx+70},${cy-40} ${cx+70},${cy+40} ${cx+4},${cy+3}`} fill="#d4a04a" stroke="#b8862d" strokeWidth="1"/>
        <polygon points={`${cx-4},${cy-3} ${cx-70},${cy-40} ${cx-70},${cy+40} ${cx-4},${cy+3}`} fill="#d4a04a" stroke="#b8862d" strokeWidth="1"/>
        <circle cx={cx} cy={cy} r={3} fill="#ff4444"/>
      </svg>
    );
  }
  if (type === "horn") {
    return (
      <svg viewBox={`0 0 ${w} ${h}`} className="antenna-preview">
        <rect x={20} y={cy-15} width={50} height={30} fill="none" stroke="#d4a04a" strokeWidth="2"/>
        <polygon points={`70,${cy-15} 200,${cy-60} 200,${cy+60} 70,${cy+15}`} fill="none" stroke="#d4a04a" strokeWidth="2"/>
        <circle cx={30} cy={cy} r={3} fill="#ff4444"/>
      </svg>
    );
  }
  return null;
}


// --- Main App ---
export default function AntennaStudio() {
  const [selectedType, setSelectedType] = useState("patch");
  const [params, setParams] = useState(() => {
    const init = {};
    for (const [type, cfg] of Object.entries(ANTENNA_TYPES)) {
      init[type] = {};
      for (const p of cfg.params) {
        init[type][p.key] = p.default;
      }
    }
    return init;
  });
  const [showCode, setShowCode] = useState(false);
  const [copied, setCopied] = useState(false);
  const [expandedGroups, setExpandedGroups] = useState({});
  const codeRef = useRef(null);

  const currentParams = params[selectedType];
  const antennaCfg = ANTENNA_TYPES[selectedType];

  const updateParam = useCallback((key, value) => {
    setParams(prev => ({
      ...prev,
      [selectedType]: { ...prev[selectedType], [key]: parseFloat(value) || 0 }
    }));
  }, [selectedType]);

  const resetParams = useCallback(() => {
    const defaults = {};
    for (const p of ANTENNA_TYPES[selectedType].params) {
      defaults[p.key] = p.default;
    }
    setParams(prev => ({ ...prev, [selectedType]: defaults }));
  }, [selectedType]);

  const code = useMemo(() => {
    const gen = generators[selectedType];
    return gen ? gen(currentParams) : "# Select an antenna type";
  }, [selectedType, currentParams]);

  const copyCode = useCallback(() => {
    navigator.clipboard.writeText(code).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }, [code]);

  const downloadCode = useCallback(() => {
    const blob = new Blob([code], { type: "text/x-python" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${selectedType}_antenna_openems.py`;
    a.click();
    URL.revokeObjectURL(url);
  }, [code, selectedType]);

  const groups = useMemo(() => {
    const g = {};
    for (const p of antennaCfg.params) {
      if (!g[p.group]) g[p.group] = [];
      g[p.group].push(p);
    }
    return g;
  }, [antennaCfg]);

  const toggleGroup = (group) => {
    setExpandedGroups(prev => ({ ...prev, [group]: !prev[group] }));
  };

  // Wavelength calculation
  const f0_val = currentParams.f0 || 2.4;
  const lambda_mm = (3e8 / (f0_val * 1e9)) * 1e3;

  return (
    <div style={{
      minHeight: "100vh",
      background: "#0a0f0d",
      color: "#c8d6c0",
      fontFamily: "'JetBrains Mono', 'SF Mono', 'Fira Code', monospace",
    }}>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@300;400;500;600;700&family=Space+Grotesk:wght@400;500;600;700&display=swap');
        
        * { box-sizing: border-box; margin: 0; padding: 0; }
        
        .antenna-card {
          background: #111a15;
          border: 1px solid #1e2e24;
          border-radius: 8px;
          padding: 12px;
          cursor: pointer;
          transition: all 0.2s;
          text-align: center;
          position: relative;
          overflow: hidden;
        }
        .antenna-card:hover { border-color: #3d6b4a; background: #152019; }
        .antenna-card.active {
          border-color: #5aad6a;
          background: #12261a;
          box-shadow: 0 0 20px rgba(90, 173, 106, 0.1);
        }
        .antenna-card.active::before {
          content: '';
          position: absolute;
          top: 0; left: 0; right: 0;
          height: 2px;
          background: linear-gradient(90deg, transparent, #5aad6a, transparent);
        }
        
        .antenna-icon { font-size: 24px; margin-bottom: 4px; display: block; filter: grayscale(0.3); }
        .antenna-name { font-size: 11px; font-weight: 500; color: #8aab8a; letter-spacing: 0.3px; }
        .antenna-card.active .antenna-name { color: #5aad6a; }
        
        .param-group {
          background: #111a15;
          border: 1px solid #1e2e24;
          border-radius: 8px;
          margin-bottom: 8px;
          overflow: hidden;
        }
        .param-group-header {
          padding: 10px 14px;
          cursor: pointer;
          display: flex;
          justify-content: space-between;
          align-items: center;
          font-size: 11px;
          font-weight: 600;
          text-transform: uppercase;
          letter-spacing: 1px;
          color: #5aad6a;
          background: #0d1510;
          user-select: none;
        }
        .param-group-header:hover { background: #121e16; }
        .param-group-body { padding: 8px 14px 14px; }
        
        .param-row {
          display: flex;
          align-items: center;
          gap: 10px;
          padding: 6px 0;
        }
        .param-label {
          flex: 0 0 180px;
          font-size: 11px;
          color: #7a9a7a;
        }
        .param-input {
          flex: 0 0 80px;
          background: #0a0f0d;
          border: 1px solid #1e2e24;
          border-radius: 4px;
          padding: 5px 8px;
          color: #c8d6c0;
          font-family: inherit;
          font-size: 12px;
          text-align: right;
          outline: none;
          transition: border-color 0.2s;
        }
        .param-input:focus { border-color: #5aad6a; }
        
        .param-slider {
          flex: 1;
          -webkit-appearance: none;
          height: 4px;
          background: #1e2e24;
          border-radius: 2px;
          outline: none;
        }
        .param-slider::-webkit-slider-thumb {
          -webkit-appearance: none;
          width: 14px;
          height: 14px;
          border-radius: 50%;
          background: #5aad6a;
          cursor: pointer;
          border: 2px solid #0a0f0d;
        }
        .param-slider::-moz-range-thumb {
          width: 14px;
          height: 14px;
          border-radius: 50%;
          background: #5aad6a;
          cursor: pointer;
          border: 2px solid #0a0f0d;
        }
        
        .btn {
          padding: 8px 18px;
          border-radius: 6px;
          border: 1px solid #2d4a35;
          background: #152019;
          color: #8aab8a;
          font-family: inherit;
          font-size: 12px;
          cursor: pointer;
          transition: all 0.2s;
          display: inline-flex;
          align-items: center;
          gap: 6px;
        }
        .btn:hover { background: #1e3025; border-color: #3d6b4a; color: #b8d6b0; }
        .btn-primary {
          background: #1a3a25;
          border-color: #5aad6a;
          color: #5aad6a;
        }
        .btn-primary:hover { background: #224a30; }
        
        .code-block {
          background: #080c0a;
          border: 1px solid #1e2e24;
          border-radius: 8px;
          padding: 16px;
          font-size: 11.5px;
          line-height: 1.6;
          overflow-x: auto;
          max-height: 600px;
          overflow-y: auto;
          white-space: pre;
          color: #8aab8a;
          tab-size: 4;
        }
        .code-block::-webkit-scrollbar { width: 6px; height: 6px; }
        .code-block::-webkit-scrollbar-track { background: #0a0f0d; }
        .code-block::-webkit-scrollbar-thumb { background: #2d4a35; border-radius: 3px; }
        
        .antenna-preview {
          width: 100%;
          height: 120px;
          display: block;
        }
        
        .info-badge {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          padding: 6px 12px;
          background: #111a15;
          border: 1px solid #1e2e24;
          border-radius: 6px;
          font-size: 11px;
          color: #7a9a7a;
        }
        .info-badge span { color: #5aad6a; font-weight: 600; }
        
        .header-bar {
          background: linear-gradient(180deg, #0d1510 0%, #0a0f0d 100%);
          border-bottom: 1px solid #1e2e24;
          padding: 16px 24px;
        }
        
        .main-grid {
          display: grid;
          grid-template-columns: 320px 1fr;
          min-height: calc(100vh - 68px);
        }
        
        .sidebar {
          border-right: 1px solid #1e2e24;
          padding: 16px;
          overflow-y: auto;
          background: #0c1210;
        }
        
        .content { padding: 16px 20px; overflow-y: auto; }
        
        @media (max-width: 900px) {
          .main-grid { grid-template-columns: 1fr; }
          .sidebar { border-right: none; border-bottom: 1px solid #1e2e24; max-height: 50vh; }
        }
      `}</style>

      {/* Header */}
      <div className="header-bar">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <div>
            <div style={{ fontSize: 16, fontWeight: 700, color: "#5aad6a", fontFamily: "'Space Grotesk', sans-serif", letterSpacing: "-0.5px" }}>
              ANTENNA SIMULATION STUDIO
            </div>
            <div style={{ fontSize: 11, color: "#4a6a4a", marginTop: 2 }}>
              OpenEMS Script Generator — FDTD Electromagnetic Simulation
            </div>
          </div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <div className="info-badge">λ₀ = <span>{lambda_mm.toFixed(1)} mm</span></div>
            <div className="info-badge">f₀ = <span>{f0_val.toFixed(1)} GHz</span></div>
          </div>
        </div>
      </div>

      <div className="main-grid">
        {/* Sidebar */}
        <div className="sidebar">
          {/* Antenna type selector */}
          <div style={{ marginBottom: 16 }}>
            <div style={{ fontSize: 10, fontWeight: 600, textTransform: "uppercase", letterSpacing: 1.5, color: "#4a6a4a", marginBottom: 10 }}>
              Select Antenna Type
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 }}>
              {Object.entries(ANTENNA_TYPES).map(([key, cfg]) => (
                <div
                  key={key}
                  className={`antenna-card ${selectedType === key ? "active" : ""}`}
                  onClick={() => setSelectedType(key)}
                >
                  <span className="antenna-icon">{cfg.icon}</span>
                  <span className="antenna-name">{cfg.name}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Description */}
          <div style={{
            padding: "10px 14px",
            background: "#111a15",
            border: "1px solid #1e2e24",
            borderRadius: 8,
            marginBottom: 16,
            fontSize: 11,
            lineHeight: 1.5,
            color: "#7a9a7a"
          }}>
            {antennaCfg.desc}
          </div>

          {/* Parameter groups */}
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <div style={{ fontSize: 10, fontWeight: 600, textTransform: "uppercase", letterSpacing: 1.5, color: "#4a6a4a" }}>
              Parameters
            </div>
            <button className="btn" onClick={resetParams} style={{ padding: "4px 10px", fontSize: 10 }}>
              Reset Defaults
            </button>
          </div>

          {Object.entries(groups).map(([group, groupParams]) => {
            const isOpen = expandedGroups[group] !== false;
            return (
              <div className="param-group" key={group}>
                <div className="param-group-header" onClick={() => toggleGroup(group)}>
                  <span>{group}</span>
                  <span style={{ fontSize: 14, transition: "transform 0.2s", transform: isOpen ? "rotate(0)" : "rotate(-90deg)" }}>▾</span>
                </div>
                {isOpen && (
                  <div className="param-group-body">
                    {groupParams.map(p => (
                      <div className="param-row" key={p.key}>
                        <label className="param-label">{p.label}</label>
                        <input
                          type="range"
                          className="param-slider"
                          min={p.min}
                          max={p.max}
                          step={p.step}
                          value={currentParams[p.key]}
                          onChange={e => updateParam(p.key, e.target.value)}
                        />
                        <input
                          type="number"
                          className="param-input"
                          min={p.min}
                          max={p.max}
                          step={p.step}
                          value={currentParams[p.key]}
                          onChange={e => updateParam(p.key, e.target.value)}
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Main content */}
        <div className="content">
          {/* Preview + Actions */}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginBottom: 16 }}>
            <div style={{
              background: "#111a15",
              border: "1px solid #1e2e24",
              borderRadius: 8,
              padding: 16,
            }}>
              <div style={{ fontSize: 10, fontWeight: 600, textTransform: "uppercase", letterSpacing: 1.5, color: "#4a6a4a", marginBottom: 10 }}>
                Antenna Preview
              </div>
              <AntennaPreview type={selectedType} params={currentParams} />
            </div>

            <div style={{
              background: "#111a15",
              border: "1px solid #1e2e24",
              borderRadius: 8,
              padding: 16,
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
            }}>
              <div>
                <div style={{ fontSize: 10, fontWeight: 600, textTransform: "uppercase", letterSpacing: 1.5, color: "#4a6a4a", marginBottom: 12 }}>
                  Quick Info
                </div>
                <div style={{ fontSize: 12, lineHeight: 2, color: "#8aab8a" }}>
                  <div>Type: <span style={{ color: "#5aad6a" }}>{antennaCfg.name}</span></div>
                  <div>Center freq: <span style={{ color: "#5aad6a" }}>{f0_val.toFixed(2)} GHz</span></div>
                  <div>Wavelength: <span style={{ color: "#5aad6a" }}>{lambda_mm.toFixed(1)} mm</span></div>
                  <div>Mesh res: <span style={{ color: "#5aad6a" }}>~{(lambda_mm / 20).toFixed(2)} mm</span> (λ/20)</div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, marginTop: 16, flexWrap: "wrap" }}>
                <button className="btn btn-primary" onClick={() => setShowCode(!showCode)}>
                  {showCode ? "▾ Hide" : "▸ Show"} Python Script
                </button>
                <button className="btn" onClick={copyCode}>
                  {copied ? "✓ Copied!" : "Copy"}
                </button>
                <button className="btn" onClick={downloadCode}>
                  ↓ Download .py
                </button>
              </div>
            </div>
          </div>

          {/* Code output */}
          {showCode && (
            <div>
              <div style={{ fontSize: 10, fontWeight: 600, textTransform: "uppercase", letterSpacing: 1.5, color: "#4a6a4a", marginBottom: 8 }}>
                Generated OpenEMS Python Script
              </div>
              <div className="code-block" ref={codeRef}>
                {code}
              </div>
            </div>
          )}

          {!showCode && (
            <div style={{
              background: "#111a15",
              border: "1px solid #1e2e24",
              borderRadius: 8,
              padding: 24,
              textAlign: "center",
              color: "#4a6a4a",
              fontSize: 12,
              lineHeight: 1.8,
            }}>
              <div style={{ fontSize: 32, marginBottom: 12, opacity: 0.4 }}>⚡</div>
              <div style={{ marginBottom: 8, color: "#6a8a6a" }}>
                Adjust parameters on the left, then click <strong style={{ color: "#5aad6a" }}>Show Python Script</strong> to generate your OpenEMS simulation.
              </div>
              <div>
                The script includes: FDTD setup, geometry creation, mesh generation, port configuration, simulation run, S-parameter calculation, impedance plots, and far-field radiation patterns.
              </div>
              <div style={{ marginTop: 16, padding: "12px 16px", background: "#0d1510", borderRadius: 6, textAlign: "left", fontSize: 11, color: "#5a7a5a", lineHeight: 1.7 }}>
                <strong style={{ color: "#5aad6a" }}>How to run:</strong><br/>
                1. Download the .py file or copy the script<br/>
                2. Run with Python: <code style={{ color: "#8aab8a" }}>python {selectedType}_antenna_openems.py</code><br/>
                3. The simulation will run and produce S11, impedance, and far-field plots
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
