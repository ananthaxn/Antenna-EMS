# RESUME.md — project archived & relocated (2026-09-04)

This project was moved off the OneDrive-synced Desktop (C: drive was full) to
**`D:\AI_OpenEMS`**. Work is paused; read this before resuming.

## New layout

| What | Old location | New location |
| --- | --- | --- |
| Project repo (code, git, tools, workspace) | `C:\Users\anant\OneDrive\Desktop\AI_OpenEMS` | `D:\AI_OpenEMS` |
| `Sim/` prior-campaign archive (~215 GB) | copy inside project | **junction** → `D:\Sim` (the real folder; verified byte-identical listing, 5,709 files) |
| Raw FDTD scratch (`runs/`) | `%LOCALAPPDATA%\antennaai\runs` (C:) | `D:\antennaai\runs` |

Nothing was deleted until the D: copies were verified (robocopy: 9,466 project files +
576 raw-run files, 0 failed; git status and HEAD identical after the move).

## Before the first session on D:

1. The Python venv **`.venv/` was moved but Windows venvs are path-bound** — recreate it:
   ```
   py -3.11 -m venv .venv
   make install
   ```
   (`antenna-studio.bat` refuses to start without `.venv\Scripts\python.exe`.)
2. Point the solver's raw-data scratch at D: (config.py reads this env var):
   ```
   setx ANTENNAAI_RUNS_ROOT D:\antennaai\runs
   ```
3. `make preflight` must exit 0 before any FDTD run (AGENTS.md rules still apply).
4. Open `D:\AI_OpenEMS` in ZCode/your editor — the old OneDrive path now only holds a
   pointer note.

## Notes

- `Sim/` is a read-only archive (AGENTS.md). It now lives directly on D:; the junction
  inside the repo keeps every path reference (`config.py: SIM_ARCHIVE = PROJECT_ROOT/"Sim"`)
  working unchanged. Do not delete `D:\Sim`.
- Move logs: `D:\aiopenems_move_project.log`, `D:\aiopenems_move_rawruns.log`.
- Uncommitted work-in-progress (20 modified files, 7 new files) moved intact — see
  `git status`.
