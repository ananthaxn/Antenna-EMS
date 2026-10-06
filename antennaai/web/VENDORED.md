# The web app: LibreChat's client, vendored 1:1

Antenna Studio's web app is [LibreChat](https://github.com/danny-avila/LibreChat)'s
own web client, copied in as it is. LibreChat is MIT licensed; its licence is in
`LICENSE` beside this file and in `LICENSES/LibreChat-MIT.txt` at the repository root.

- **Source:** https://github.com/danny-avila/LibreChat
- **Tag:** `v0.8.8-rc3`, commit `1df448481075d37484f11c4751dc3f60314ee651`
- **Copied on:** 2026-09-23
- **What was copied:** every git-tracked file under `client/`,
  `packages/client/` and `packages/data-provider/`, plus the root
  `package-lock.json` and `LICENSE`. Nothing else from LibreChat (no server,
  no `api/`, no MongoDB).

## How it runs

LibreChat's server is not used. Antenna Studio's own server (`antennaai.webapi`, Python)
answers the same HTTP API the client calls, in the same shapes, backed by
Antenna Studio's store and Antenna Studio's agent. The shapes were recorded from a real
LibreChat v0.8.8-rc3 server; see `src/antennaai/webapi/lc/`.

`python tools/webdev.py` installs the packages (`npm ci`), builds the client
(`npm run build`) when anything here changed, and serves it with the API on
one port.

## Files that are Antenna Studio's, not LibreChat's

Everything is upstream code except the following. Antenna Studio's lines in upstream
files are marked with an `ANTENNA` comment.

| File | Status |
| --- | --- |
| `package.json` (this folder) | **Antenna**: LibreChat's root `package.json` trimmed to the three workspaces above, with the build scripts |
| `.gitignore`, `VENDORED.md` | **Antenna** |
| `client/src/components/Antenna/` (all files) | **Antenna**: the antenna panel, its header button, the project page's designs and documents, and the calls to `/api/antenna/*` |
| `client/src/components/Chat/Presentation.tsx` | upstream + **ANTENNA** lines: the antenna panel uses the right-hand panel slot when no artifact or sub-agent thread is open |
| `client/src/components/Chat/Header.tsx` | upstream + **ANTENNA** line: the antenna button in the header |
| `client/src/components/Projects/ProjectWorkspace.tsx` | upstream + **ANTENNA** lines: the designs and documents cards on a project's page |
| `client/src/hooks/SSE/useStepHandler.ts` | upstream + **ANTENNA** lines: tool-call deltas keep the host's `progress` fraction and `progress_message` (0.6.9: slow-tool progress on the live tool row) |
| `client/src/components/Chat/Messages/Content/ToolCall.tsx` | upstream + **ANTENNA** lines + prop: an in-progress row shows the streamed progress text instead of a static "running…" |
| `client/src/components/Chat/Messages/Content/Part.tsx` | upstream + **ANTENNA** line: the generic tool card receives `progressMessage` |
| `packages/data-provider/src/types/agents.ts` | upstream + **ANTENNA** fields: `progress` / `progress_message` on `ToolCall` and `ToolCallChunk` |

## Updating LibreChat

1. Check out the new LibreChat tag beside this repository.
2. Copy `client/`, `packages/client/` and `packages/data-provider/` over these
   folders, then re-apply the `ANTENNA` lines in the three upstream files above
   (search for `ANTENNA`).
3. Record a chat, a tool call, an approval, an upload and a project chat
   against a real LibreChat server of the new version and compare the traffic
   with what `src/antennaai/webapi/lc/` sends; update it where the shapes changed.
4. Run `npm ci && npm run build` here and `pytest tests/test_librechat_api.py`.

## ANTENNA: English translation file (added 2026-09-27)

`client/src/locales/en/translation.json` is **not tracked** by upstream
LibreChat (their tooling generates it), so the 1:1 vendored copy was
missing it and vite refused to build (`Could not resolve
'./en/translation.json' in src/locales/i18n.ts`).

- Source: upstream LibreChat **v0.8.8-rc3**, MIT licence,
  `client/src/locales/en/translation.json`
  (raw.githubusercontent.com/danny-avila/LibreChat/v0.8.8-rc3/...).
- It is intentionally force-added past the repo's `.gitignore` rules (ignore
  rules for untracked per-language files; the English file is explicitly
  un-ignored with a comment).
- ANTENNA rule: when upgrading the vendored client, refresh this file from
  the same upstream tag.
