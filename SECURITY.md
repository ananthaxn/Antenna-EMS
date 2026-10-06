# Security Policy

Antenna Studio is a **local** application. The server binds to 127.0.0.1,
rejects any non-loopback `Host`/`Origin` header (DNS-rebind defense), and has
no login — do not expose it to a network (a `--host 0.0.0.0`-style launch is
not supported by the launchers).

## Model tool calls are controlled

- The agent can only call the 28 listed tools; anything else is refused.
- Destructive tools (`delete_run`, `delete_all_runs`) require the person's
  explicit approval: a typed message naming the run, or the approval card.
  Model output can never approve its own gate.
- The LLM never touches the solver directly; parameters pass
  `runner.PARAM_RANGES` validation before any simulation.

## Paths and secrets

- Uploads and documents are stored under the project documents dir; document
  reads are name-jailed to that directory.
- API keys live in `%LOCALAPPDATA%\antennaai\ai.json` (never in the repo).
- No `eval`/`exec`/`pickle`; YAML is `safe_load`; SQL is parameterized.

## Known open items

- npm advisories in the vendored LibreChat client: inherited from upstream
  (same set Fanout Studio documented in its SECURITY.md). The express-based
  code paths are never executed here — the server is Python. Run
  `npm audit fix` (non-forced) in `antennaai/web` when convenient.
- Uploads have no size limit yet (read fully into memory).
