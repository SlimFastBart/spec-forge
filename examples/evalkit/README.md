# evalkit: ten specs for a project built from scratch

`evalkit` is a small evaluation harness for LLM prompts (cases, deterministic checks, an LLM judge, saved runs,
comparisons with confidence intervals, reports, a CLI). The agent builds it from ten chained specs, each merged into
`main` after verify, review and (for the last task) the verifier.

    uv run python tools/run_chain.py --seed examples/evalkit/project --specs examples/evalkit/specs \
        --sessions examples/evalkit/sessions --name evalkit --work chain-work --builder-cmd "claude"

The finished project is the git repository `chain-work/evalkit`, with one merge per task. Costs about USD 4 to 6.
