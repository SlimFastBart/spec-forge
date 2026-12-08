# Web adapter

Copy `spec-forge.json` to the root of a web project and edit it. The only stack-specific part is `verify`: any command
that exits 0 when the project builds and its tests pass (`npm test`, `pnpm test`, `npm run build && npm test`). The
verify step appends `BUILD: PASS` or `BUILD: FAIL` from the exit code, so no wrapper script is needed.

Run: `python -m spec_forge.watch_cli --project DIR` (needs a session file for review and verifier, see
`docs/ARCHITECTURE.md`; without one the builder runs alone).
