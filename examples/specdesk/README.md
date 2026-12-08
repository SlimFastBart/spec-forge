# specdesk: phase 0 specs

Seed and specs of [specdesk](https://github.com/SlimFastBart/specdesk), a local chat that turns a sentence into a spec.
Phase 0 is five chained specs (stream parser, turn runner, store, HTTP API, chat page).

    uv run python tools/run_chain.py --seed examples/specdesk/project --specs examples/specdesk/specs \
        --name specdesk --work chain-work --builder-cmd "claude"

The finished project is the git repository `chain-work/specdesk`. Later phases add their specs to that repository.
