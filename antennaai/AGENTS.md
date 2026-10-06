# Antenna Studio — product rules (enforced by programs, reviewed by people)

## Make is the only interface
Every entry point goes through the Makefile in this directory. Never invoke
`openEMS.exe` by hand; never hand-edit a design's run folders.

## File boundaries
- Only `src/antennaai/core/common.py` and `src/antennaai/core/antennas.py` may
  import CSXCAD/openEMS or spawn the solver. Everything above goes through
  `core/runner.run_antenna`.
- Raw FDTD output goes ONLY to the local scratch root
  (`%LOCALAPPDATA%\antennaai\runs`, override `ANTENNAAI_RUNS_ROOT`) — never
  into any synced folder. Small artifacts (metrics.json, plots, antenna.xml)
  publish into the design directory under `<design>/runs/<tag>/`.
- The LLM only proposes numeric parameters through tools; every parameter
  passes `runner.PARAM_RANGES` validation.

## Design integrity
- `design.json` is written only through `Design.save()` (atomic) and only from
  `EditDesignSession` tools — never hand-edit.
- Destructive tools are `CONFIRM_GATED`: the person's typed approval naming
  the run, or the approval card. Nothing else approves.
- Undo snapshots are taken once per turn, on first mutation.

## Physics honesty
- Report resonance at the frequency actually measured, not the target.
- A "pass" means the FDTD result met the spec in metrics.json.
- Never claim specs met without a run recorded in the design ledger.
- One or two parameter families per iteration; `fast` profile for exploration,
  `full` only as the final confirmation run.

## Evidence rule
Every success claim in a PR or a session summary carries the command and its
full output. A fix is proven by first reproducing the failure.
