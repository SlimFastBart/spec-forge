# specdesk: working rules

specdesk is a local web chat (FastAPI backend, browser front end) that turns a sentence into a spec and queues it for
spec-forge. Read `docs/ROADMAP.md` for the current phase and `docs/DECISIONS.md` before changing structure.

- Every decision that changes behaviour, structure or a default goes into `docs/DECISIONS.md` (context, decision, consequence).
- Behaviour changes need a test that fails before the change and passes after it.
- Keep one file-based source of truth: conversations and usage in SQLite, the queue in spec-forge's inbox files.
- Never call the Anthropic API. The model is reached only through the `claude` command line tool.
- Tests never call a real model; they use a fake `claude` script or an injected runner.
- Commit messages: short imperative subject, the reason in the body when it is not obvious.
