# Antenna Controller — Recovered Firmware (from Google Takeout)

**The `.ino` file itself never made it into the export** — it lived in Arduino IDE temp sketch folders (`sketch_jul4a.ino`, `sketch_mar4a.ino`) on the PC and was never uploaded to Drive. Everything below was recovered **verbatim** from the Gemini Apps activity logs in the Takeout, where the full sketches were pasted during debugging sessions, plus the compiled Intel HEX dump.

## Files

| File | What it is | Date | Provenance |
|---|---|---|---|
| `Antenna_Controller_UNO_FINAL.ino` | **The final working firmware** ("The Final Code") — compiled to HEX and shared with the Bangalore team | Jul 13, 2026, ~7 PM | Gemini's full corrected reply in `ananthakrishnanpa1/My Activity/Gemini Apps/MyActivity.html`, stored verbatim |
| `v3_uno_older_limit-switches_hardcoded-sweep.ino` | Older UNO build (limit switches, hardcoded 0–180° sweep, no diagnostics) | pasted Jul 13, 2026 7:04 PM | his own paste, same session |
| `v0_dec24_dual-axis_az+el_TRUNCATED.ino` | Original two-axis (azimuth + elevation) design, 3200 steps/turn, dual encoders/TB6600 | Dec 24, 2025 | his paste (Google truncated the stored copy mid-`updateDisplay`) |
| `_antenna-controller-code-fragments.txt` (workspace root) | All 18 rotator-code entries from both accounts, incl. the two Giga R1 variants (Mar 18: `AzPulsPerTurn=1600`, 0.1°/5°/10° step modes, homing) | Mar–Jul 2026 | flattened text |
| Workspace root: `_antenna-controller-UNO-final-verbatim.txt` | The raw Jul 13 paste + Gemini's reply, unformatted | — | — |

## Chain of evidence that the FINAL file is what actually ran

1. **Aug 5, 2026** (paananthk account): he pasted the **compiled Intel HEX** into Gemini and asked if it could be reverse-engineered. I decoded the HEX payloads (~16.7 KB) — the embedded strings match the FINAL code exactly: `"SYSTEM BOOT SEQUENCE"`, `"SYSTEM BOOTING.."`, `"[TEST] Checking I2C Bus (LCD)... "`, `">>> CRITICAL FAULT: I2C LCD Disconnected or wrong address!"`, `" [OK]"`, `" [FAIL]"`.
2. **Jul 4, 2026** (paananthk): compile errors from `sketch_jul4a.ino` (stray `\302\240` = UTF-8 `°` characters pasted from Gemini output) — the known copy/paste bug of this session.
3. **Jul 13, 2026** (pa1): the "recheck the code" paste + Gemini's reply identifying it as the outdated build and supplying The Final Code, with HEX-export instructions (Sketch → Export Compiled Binary → `.ino.hex` → XLoader).

## Firmware summary (FINAL version)

- **Hardware:** Arduino UNO R3 · TB6600 (PUL 8 / DIR 9 / ENA 12, active-low enable) · NEMA 17 · KY-040 encoder (CLK 2 / DT 4 / SW 5) · 16×2 I2C LCD at 0x27 (SDA A4 / SCL A5) · 12–24 V motor supply, 5 V logic. Limit switches were designed (A2/A3) but **removed** in the final build ("no physical limit switches installed").
- **Tuning:** TB6600 DIP switches OFF/OFF/OFF = 32× microstep = `AzPulsPerTurn 6400` → 17.78 pulses/° (0.056°/pulse).
- **Features:** boot diagnostics (I2C probe + encoder-short check + "ALL SYSTEMS GO" with custom checkmark glyph); encoder control with **[FIN] 1°/click ⇄ [FST] 10°/click** (short click toggles, long press = drive home); serial commands `G<angle>`, `+<angle>`, `−<angle>`, `SWEEP [a b]` (custom range, bounces), `STOP`; 200 ms non-blocking LCD refresh (`AZ T:x° [FST]` / `AZ A:y°` / `SWEEP a°-b°`); verbose `[CMD]/[UI]` serial logging at 115200.

## ⚠ One fix needed before compiling

The recovered final code still contains **literal `°` characters inside `Serial.print(...)` strings** (the `checkButton`, `checkSerialCommands` and SWEEP readout lines). avr-gcc rejects these (the exact `stray '\302' / '\240'` errors seen on Jul 4). Replace each `°` with `(char)223` or `"\xB0"` — or delete them — before compiling. The LCD code already uses `(char)223` and is safe.
