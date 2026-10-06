# Engineering Projects Inventory — from Google Takeout (3 accounts)
Compiled 2026-10-05. All paths relative to workspace root. Primary account: `ananthakrishnanpa1/` (Hyderabad era, Sep 2025+); `ananthanxijk/` holds the college-era artifact.

---

## 1. GBL-001 — 3-Axis Brushless Camera Gimbal ★ flagship (Dec 2025 → Apr 2026)

**Final system (built & photographed):** `ananthakrishnanpa1/Drive/My Laptop (2)/GBL-001/` — Readme, BOM xlsx, `Code/GBL_001_Code.txt` (489 lines), datasheet Rev 1.0, 6 build photos (IMG_0657–0662), full Fusion 360 + SolidWorks CAD + STEP/STL + renders. Bike-handlebar camera gimbal, ~410 g payload.

- **Hardware:** ESP32-WROOM-32; 3× T-Motor GB4106 brushless (12N14P); 3× DRV8313 (SimpleFOC Mini v1.0); 2× MPU6500 IMU (base 0x68 + camera 0x69); 2× AS5600 magnetic encoders; 12 V/3S LiPo.
- **Control:** SimpleFOC 2.3.4 + custom struct-based **Madgwick AHRS at 500 Hz** on two I2C buses (encoders share 0x36 → split across Wire/Wire1). Pitch & yaw closed-loop angle (AS5600 feedback), roll open-loop; live serial tuning (VL/AP/AY/VP/VI/BT, direction flips `DP-1 DR-1 DY-1`, yaw decay `YD0.9995`).
- **Mechanical:** Fusion 360 frame (Yaw_Arm, Rotor_Lid, Pitch_Arm_Camera_Holder, Magnet_Holder_V2…) + SolidWorks handlebar camera holder (parts literally named "Chromag Fubar" clamp, C Clamp, ball joint). Related CAD in `Embedded & IoT/STEP/`.

**Evolution trail (each stage has artifacts):**
| Date | Stage | Evidence |
|---|---|---|
| 2019-04 | Tutorial baseline (Dejan/HowToMechatronics MPU6050-DMP + 3 servos) | `Gimbal Projects/DIY_Arduino_Gimbal_Code...` |
| 2025-12-10 | First CAD: SolidWorks 360-camera gimbal around GB4106 | `Gimbal Projects/Project Gimbal/` (MAIN ASSEMBLY.SLDASM, GB4106_*.SLDPRT, `Damper.SLDPRT`) |
| 2025-12-22 | Hardware purchase list (pinned Keep): SimpleFOC Mini, AS5600, MPU-6050, ST7735 TFT | `Keep/Gimbal Stabilization_.json` |
| 2026-01-05–08 | STM32 Nucleo phase: CubeMX `Gimbal_Electronics_V1.ioc` (STM32H7A3ZIT6Q, I2C1+SPI1+TIM1); firmware **compiled** (RFMW.elf, arm-none-eabi 13.3, Cortex-M7); TIM1 3-phase PWM + motor-driver enable; GB4106 mounting dims txt; `GM_gimbal_base.SLDPRT`, `GM3.asm` gearbox assembly | `My laptop/RFMW/`, `Drive/.metadata/` |
| 2026-01-23 | DIY **optical slip ring** shopping list (brass tube, 608ZZ, Toslink + L14G2 phototransistors) for continuous yaw — planned, not built | `Keep/Slip Ring Project Shopping List_.json` |
| 2026-02-18–21 | Fusion 360 mechanics finalized ("Parts Remaining" print-ready STEP/F3D) | `My Laptop (1)/Gimbal/` |
| 2026-03-02–25 | Nucleo bring-up: AS5600 yaw test (`3_Axis_Gimbal/src/main.cpp`); open-loop phase 1 (`gimbal_phase1_openloop.ino`: 3× BLDCMotor(7), 3PWM, velocity_openloop @2 rad/s + MPU6500 noise diagnostic) | `Embedded & IoT/Gimbal Projects/` |
| 2026-03-31 | ESP32 firmware `Yetagimbal.ino` (555 lines, Madgwick quaternions, "no DMP… used by Betaflight/ArduPilot") | `Embedded & IoT/Arduino/Yetagimbal/` |
| 2026-04-09 | **GBL-001 final build** — docs, BOM, photos | `My Laptop (2)/GBL-001/` |

**Dead ends / side branches:** `Gimbal_Yaw_Test` & `MiG29_Gimbal` (empty PlatformIO scaffolds — a MiG-29-style aircraft camera gimbal idea never started); extra CubeIDE workspaces `Encoder trial`, `Gimbal_Calibration`, `Gimbal_New`, `STM411_Gimbal`, `Gimbal_H7`, `GB4106`, `SimonK` (My Laptop 1/2 Documents). A mid-debug serial diagnosis is preserved in `Drive/Mobile/DebtPulse-Mobile/src/components/Diagnosis From Your Serial Data.txt` ("motor spinning uncontrollably fast in micro-bursts… that is the brrrrr" — IMU 180° offset) + `Working_gimbal_code.txt` (STM32 TIM2/TIM1 variant).

---

## 2. Luneburg Lens Generator (Jan 28 → Feb 8, 2026)

Gradient-index lens antenna (3D-printed perforated sphere; hole size emulates n(r); base material PLA εr≈2.1). Based on a 2023 UTN FRBA PyMesh/Docker university project, heavily modified by him.

- `Drive/Automation & Scripts/PowerShell/LuneburgLensGenerator-1/Luneburg.py` — original **wideband 0.5–18 GHz, 200 mm Ø** (k=100), X-band README.
- `Drive/Luneburg-2.py`/`-3`/`-4` (identical) — **modification for 20–25 GHz**: k→45, **90 mm Ø**, lattice 5.625 mm < λ/2 @25 GHz → `luneburg_20-25ghz.stl`.
- Solid Edge STL imports: `luneburg(1..4).par/.asm/.stl`, `luneburg_25ghZ_.asm` (logs dated Jan 30 & Feb 7, 2026, Ryzen 5 7530U).
- `Drive/Luneburg_Lens_accurately_placed.txt` — openEMS scene: **WR-42 horn feed** 120 mm from lens, Gaussian excite 22.5±2.5 GHz → K-band lens-antenna far-field simulation.

---

## 3. Wankel Rotary Engine for an Agricultural Drone (Mar 9 → May 2026, recurring to Aug)

Goal (his own words, NotebookLM blueprint): a Wankel engine for a **farm-spraying fixed-wing drone** — 50 kg payload, 100–200 km range, 1–2 h endurance, aluminium, air-cooled → settled target **200 cc, <12 kg, 25–30 HP** (≈250 W/kg, MTOW ~85–90 kg). Benchmarks studied: **UEL AR741** (208cc/38 HP/10.7 kg, RQ-7B Shadow) and **LiquidPiston XTS-210**. Geometry from Yamamoto's equations: e=10, R=70, K=7, width 55 → ~200 cc (a **294 cc / 40 HP @6000 rpm** variant modeled, "inspired by public XR50/AR801 specs"); CR 9–10:1; Nikasil-coated 6061/7075 housing, steel apex inserts, 4340 eccentric shaft, 50:1 premix, EFI, side ports.

- **Modelica 1-D simulations** (`Drive/My computer/Documents/New projects/`, May 7 2026): `WankelSuperchargerSimulation.mo` (294cc + belt Roots SC 1.60 ratio, 42 kPa boost) and `WankelForcedInductionComparison.mo` (**supercharger vs turbo (62 kPa, spool lag modeled) vs twincharged (90 kPa cap)**); `.mos` OpenModelica run scripts, 0–8 s throttle ramps. "Suitable for concept sizing, not CFD."
- **FreeCAD Python CAD generation** (same day): `make_roots_supercharger.py` (3-lobe Roots blower, timing gears, pulley), `make_wankel_supercharged_assembly.py` (trochoid housing cutaway, Reuleaux rotor, eccentric shaft, intake/SC/plenum/radiator/exhaust, imports the Roots STEP), `make_turbo_and_twincharged_assemblies.py` (rhb31-style turbo, wastegate, intercooler; combined twincharged). Exports FCStd + STEP.
- **Assumption study** (`My laptop/Desktop/Projects/Codex Mark I/wankel_assumption_estimate.ps1` + HTML, Apr 13 2026): two-rotor 1.3 L (Mazda 13B-scale) BMEP 650/850/1050 kPa × 3000–9000 rpm sweep → base 850 kPa @7000 = **128.9 kW / 172.9 HP**, 386.8 kW waste heat, 1.44–2.16 HP/kg. Honest caveat in output: "not a CAD/CFD result."
- **NotebookLM "Wankel Engine"** notebook (created Apr 16 2026): source = his own Gemini-chat design blueprint; follow-up chats on heat/friction solutions. ~151 Wankel Gemini queries Mar 9–Aug 6 2026 (first: "What is the engine behind shahed drone?").
- Related: `QUINN_LUCAS_project` Wankel drawing PDFs (rotor, housing, crankshaft, plates) on Desktop; "Mechanical Engineering" NotebookLM masterclass (May 5, self-study).

---

## 4. PLFM_RADAR / "AERIS-10" study (cloned Jun 3, 2026)

Local git clone of `github.com/NawfalMotii79/PLFM_RADAR` — open-source **10.5 GHz pulse-LFM phased-array radar** (3 km / 20 km variants; 8×16 patch or 32×16 dielectric-filled slotted-waveguide array; ±45° electronic steering). Complete alpha package: Eagle schematics/boards (10-layer main board, 6-layer freq synth, 4-layer RF PA), gerbers+BOM/CPL, RO4350B laminate notes, power-sequencing xlsx, drawio system diagram, openEMS/MATLAB waveguide sims, firmware + GUI. Key silicon: 16× ADTR1107, 4× ADAR1000, 2× LTC5552, ADF4382, AD9523, XC7A50T FPGA, STM32F746, QPA2962 10 W GaN PA. → `Drive/My computer/Documents/New projects/PLFM_RADAR/`

**His own follow-on sim (same day, Jun 3 2026):** `openems_quartz_slotted_wg_10p5GHz.py` — FDTD model of a **quartz-filled (εr=3.8) slotted waveguide at 10.5 GHz** (12–32 slots, 9.5–11.5 GHz sweep, TE10 ports). Diagnostic run: fc=5.79 GHz, λg=17.56 mm, **S11 −3.33 dB / S21 −7.54 dB** — geometry valid, match untuned (his own comment admits weak coupling). Plus `openems_quartz_diagnostic_sanity/` plots. Also downloaded the arXiv radar-camera-fusion paper (2304.10410v2, Jan 15 2026).

---

## 5. Orca Robotic Hand (+ Robotic Arm predecessor) (Jan → Jun 2026)

Tendon-driven 3D-printed robotic hand (open-source ORCA Hand).
- **Robotic Arm scoping** (Keep, Jan 2 2026): 2× XL330-M288-T Dynamixel + shield + 40× MR84ZZ + 40 lb fishing-line tendons + PTFE guides ≈ **₹10,817** — superseded.
- **Orca Hand Phase 1 (Index+Thumb)** (Keep, Jan 3 2026): ≈ **₹17,435**.
- **ORCA V2 Feetech BOM** (`paananthk/Drive/ORCA_V2_Feetech_BOM_Pricing.xlsx`, generated Jun 18 2026): 17× Feetech HL-3915 + HL-3930 wrist serial servos, FE-URT-1/2 interfaces, ~60 bearings, N42 magnets, silicone-cast skins (mold folders), CNC aluminium plate; **est. ₹65,000–90,000 + GST**, AliExpress + Evelta/Robu sourcing plan. 56 Gemini threads on Dynamixel/Feetech firmware (bus speed, calibration, torque loops). Print files referenced at `Desktop/ORCA_V2_Hand/`.

## 6. Arduino Antenna Controller / Rotator (Dec 2025 → Sep 2026) ★ second-richest trail

A stepper-driven antenna positioner (azimuth rotator) built from an Arduino + TB6600 drivers, matured from a Hackster.io clone into a defence-adjacent antenna tracker shared with a "Bangalore team".

- **Seed (Dec 22–23, 2025):** shared `hackster.io/viorelracoviteanu/arduino-antenna-controller-for-rotators-with-stepper-motors` with Gemini — "What to be purchased?" then next day **"I have all the parts, tell me in very detail how to build this step by step!"**. The Keep note "Arduino Antenna Controller Materials" (created Dec 22 15:09 IST, edited Dec 23): **Arduino Giga R1, 2× TB6600, 2× rotary encoders w/ push-button, 16×2 RGB I2C LCD, 4× limit switches 5 A, steppers, PSU, DMM**. (The Giga R1 entered via the gimbal: Dec 16 "How to interface Arduino R1 giga with GB4106 T-Motor", Dec 22 "Teach me C coding… to control a T-motor GB4106 using an Arduino Giga R1 and Simple FOC".)
- **Hardware bring-up:** Dec 24 — stepper coil identification ("How to check stepper motor wiring (2 phase) with multimeter… A+ A-") + YouTube canvas; Jan 6 — button-reverses-rotation code; Feb 24 — **"I have a stepper motor 42BYGH40-A-24DH, NO.241101 and a Micro Stepper driver"** (NEMA 17, 40 mm); Mar 4 — "It is working now, now give me the code to simply rotate the motor"; **Mar 18 — "It is working on Arduino UNO now and Arduino Giga R1 as well. Now If I am encasing this one in a box…"**.
- **Firmware (mature, Jul 13, 2026 session):** position mode + **SWEEP mode** with relative-angle commands, fine/fast speed toggle, 16×2 LCD UI (`AZ Mode: SWEEP`, `AZ T:<target>° [FST]/[FIN]`, `AZ A:<current>°`), TB6600 microstepping at **6400 pulses/turn** (`AzPulsPerTurn`), KY-040 encoder (CLK 2 / DT 4 / SW 5), LCD on A4/A5, boot self-checks (encoder short on pin 5, I2C fail), limit handling. Asked Gemini to compile to **HEX**, then: **"Can this hex file be used to see the source code… I really do not want this to leak?"** and **"make an executable file… so that I can share the exe file to the Banglore team and not the full code?"**. No sketch survives in Drive — but AccelStepper + LiquidCrystal_I2C libraries are backed up in `Embedded & IoT/Arduino/libraries/` and their keyword files in `My Laptop (2)/Text files/Keywords/`.
- **Power questions:** TB6600 supply wiring, NEMA 17 current via DIP switches (May 8), 12 V 3S Li-ion pack with BMS + charge gauge + on/off switch (robu.in "Pro-range 18650 6000 mAh 3S" considered; **Bonka 3S1P 11.1 V 35C/70C 1500 mAh** planned inside the box, Apr 17).
- **Mechanical / tracker CAD:** downloaded GrabCAD **"antenna tracker v3" (AT3 assembly v22/v23)** — NEMA 17 (17HS15-1684S-HG10) + NEMA 23 (23HS22-2804S-HG5) geared steppers, **Leadshine DM542T** digital drives, S-100-24 PSU, HTD belt pulleys (1.7″/1.8″/2″), McMaster 6383K257 bearing + 6435K18 shaft collar, h/v antenna rods, bearing blocks, enclosure. Its **WQ-46…WQ-68S** part family downloaded as STEP zips **Apr 17, 2026** (WQ-68S uploaded to Gemini same day 12:36 PM), split into `Desktop/ACC/To be printed` vs `To be Purchased` on Apr 20–21 (re-exported WQ-50C_03/WQ-51S_03; `WQ-51-03.3mf` print file). Enclosure: **"I am making a casing for Antenna controller, I want to make Louver vents"** (Apr 17), TB6600 + battery + Uno mounting screws (Apr 18); `Desktop/Antenna Controller Box/` holds downloaded models of Uno, LCD, KY-040, TB6600, LiPo for box layout.
- **The application (May 14, 2026):** mounting a **horn antenna (enclosure 150×130×80 mm) on a tripod — "we are tracking artillery shells with this antenna, this antenna is on the side of these guns"** (with WhatsApp photos of gun-mounted antennas); wanted MIL-STD, shockwave-resistant tripods (₹25k–80k budget explored), EG08A2-style manual pitch handle, landed on surveyor-tripod + camera-tripod advice; May 22 — **"I 3D printed this already, rest are supposed to be made with Aluminium!"** (antenna mount prototype printed; L-brackets).
- **Afterlife (Sep 15, 2026):** had Gemini write it into his resume for a Boeing/Lockheed-connected auditor: *"designing a lot of parts such as 100 mm half bowl mount for tripod, horn antenna enclosure for optimum radar working and the design did not affect Tx or Rx, tripod antenna mounts and 3 axis gimbal design was also done by me"*.
- **Related:** Drive-root geared pan/tilt parts (23 & 42-tooth gears, 4×8×3 bearings, McMaster hardware, `Yaw Arm.cfg` Dec 18, `RFMW_Arm_V1.cfg` Jan 3); slip-ring deep-dive chats (Jan 22 – Feb 10: history, DIY fiber-optic slip ring, MSC 22-08A commercial units) for continuous rotation; and the parallel office **AEWS** thread (`AEWS_Antenna.step`, "AEWS Housing and other parts Fabrication Request" email, Jul 23 2026). Purchase evidence: only Robu.in newsletters in mail (no order emails), but "I have all the parts" (Dec 23) + physical bring-up logs prove hardware in hand.

## 7. ROV buoyancy study (college era, pre-2023, Kerala)

`ananthanxijk/Drive/ROV Buoyancy.xlsx` — DIY underwater ROV buoyancy budget: acrylic hull 2.3 L, PPR frame, foam blocks, thrusters+ESCs, ballast → **5.6 L displacement vs 5.2 kg** (~0.4 kg positive). Spreadsheet only; predates the Sutherland job (pre-2023).

## 8. DebtPulse — mobile app (software)

`Drive/Mobile/DebtPulse-Mobile/` — Expo SDK 54 / React Native **US National Debt tracker** (iOS+Android, com.ananthakrishnan.debtpulse): live counter 20×/s, per-citizen debt, 1990–2026 sparkline, tax calculator, treemap, EAS build docs. Feature-complete. (Also two "AI agent" automation skills: daily 8:30 PM email summary + Hyderabad weather.)

## 9. Arduino networking bring-up (embedded misc)

`Embedded & IoT/Networking Projects/` — 8 sketches: Ethernet/WiFi pager + chat servers, W5500 lwIP tests (ESP32 + WIZnet W5500), NetApiHelpers library. Groundwork for the IoT projects.

## 10. Work-adjacent (iRFMW) artifacts inside the personal export

`My Laptop (2)/Work/3D_Design_Files/`: `AEWS_Antenna.step`, `ANTENNA-FIXTURE-GA.STEP`, 360° payload assembly, antenna-sim.jsx, `main_pitch_closedloop.c` — defence-adjacent antenna/gimbal work files (filenames only). `My laptop/RFMW/` = the STM32H7A3 gimbal-motor-controller workspace described in §1.

## Side items
- `Codex Mark I` — personal local-LLM "memory vault" (Codex CLI + Obsidian + qwen2.5-coder:7b via Ollama; FreeCAD + openEMS on an i9-14900K); CPU/GPU burn-in tests May 7 2026.
- `flexible-phoneholder-1.snapshot.1` — Autodesk Inventor handlebar phone mount (Jan/Apr 2026) — proto of the gimbal mount.
- 3D-printing e-book, ST Nucleo-144 manual (Dec 29 2025).

---

## Timeline arc
**College (pre-2023):** ROV buoyancy study → **Dec 2025:** antenna controller CAD + gimbal project opens → **Jan 2026:** STM32/Nucleo gimbal firmware (compiles), slip-ring + robotic-arm planning → **Feb:** Luneburg lens (X-band → 20–25 GHz, openEMS horn-fed sim) → **Mar:** gimbal ESP32/Madgwick phase, open-loop motor spin-ups → **Apr:** GBL-001 finished & photographed; Wankel sprint (200 cc farm-drone engine, NotebookLM blueprint) → **May 7:** Wankel Modelica turbo/SC/twincharged sims + three FreeCAD parametric assemblies in one day → **Jun:** AERIS-10 radar clone + own quartz slotted-waveguide openEMS sim; Orca V2 Feetech BOM → recurring Wankel/radar threads through Aug 2026.

**Patterns:** heavy AI-assisted engineering (hundreds of Gemini/Codex threads); CAD across SolidWorks, Solid Edge, Fusion 360, Inventor, FreeCAD; embedded across Arduino → STM32CubeIDE → PlatformIO/ESP32; RF tooling openEMS; consistent ₹-budgeted procurement discipline; nothing purchased for the radar/Wankel (design-study stage), Orca V2 at ordering stage, GBL-001 fully built.
