---
name: antennaai-working-rules
description: Working standard for the antenna-v01 repo (Antenna Studio) - evidence rules, file boundaries, solver discipline
---

# Antenna Studio working rules

1. **Evidence or it didn't happen.** Every success claim = the command + its
   full output. Prove a fix by reproducing the original failure first.
2. **File boundaries (see antennaai/AGENTS.md):** only `core/common.py` and
   `core/antennas.py` touch CSXCAD/openEMS; raw FDTD data only in the local
   scratch root, never in synced folders; designs change only through
   `EditDesignSession` tools.
3. **Diagnose before fixing** crashes and data-shaped bugs; a passing FDTD
   means the metrics in metrics.json met the spec — nothing else counts.
4. **Make is the interface.** `make preflight` must pass before any FDTD.
   Never call the solver binary by hand.
5. **Do not modify** `legacy/` (frozen reference of the D: drive project) or
   the sibling Fanout Studio repo (`C:\Users\anant\src\fanout-v04`) — read-only.
