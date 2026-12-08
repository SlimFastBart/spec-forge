# Roadmap

One sentence in a web chat becomes a spec, a queued task and a report. Estimates are guesses to confirm after phase 0.

| Phase | Weeks | Gate |
|---|---|---|
| 0 Skeleton | 1 | Chat through `claude -p` with session resume streams into the browser |
| 1 Intake | 2 | Sentence, questions and a Markdown spec that spec-forge accepts unchanged |
| 2 Context | 3 | The spec refers to real files and existing tests of the repository |
| 3 Queue and panel | 4-5 | A task from the chat reaches a green result; the panel shows cost and the 5h limit |
| 4 GitHub | 6 | An issue starts a task and the result comes back as a pull request |
| 5 Evaluation | 7 | [evalkit](https://github.com/SlimFastBart/evalkit) scores spec quality; a regression blocks a prompt change |

## Phase 0 (in progress)

- [x] Spike: streaming, session resume and the usage window through `claude -p` (docs/SPIKE-claude-p.md)
- [ ] Stream parser, turn runner, conversation store, HTTP API with server-sent events, plain chat page
