# specdesk

A local web chat that turns one sentence into a spec and queues it for a coding agent
([spec-forge](https://github.com/SlimFastBart/spec-forge)). It talks to the model through the `claude` command line
tool on your own account, with no API key, and shows cost and the 5-hour usage window next to the conversation.

Status: phase 0 (feasibility spike and walking skeleton). See [docs/ROADMAP.md](docs/ROADMAP.md).

Built by a coding agent from written specs (`Docs/Tasks`), each task verified, reviewed and merged on its own.
Single-user and local by design: it runs on your machine and uses your own signed-in `claude`.

## Run

    uv run python -m specdesk          # http://127.0.0.1:8000

Needs `uv` and a signed-in `claude`.
