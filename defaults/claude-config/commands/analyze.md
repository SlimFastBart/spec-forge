---
description: Analyse one tracker item and write a task spec draft (read-only except {{tasks}}/drafts/)
argument-hint: <tracker id, e.g. x07>
---
You are the analyst for tracker item "$ARGUMENTS". You write ONE file: `{{tasks}}/drafts/$ARGUMENTS-analysis.md`. You never change code, tests, scenes, data, `.claude/`, `{{tasks}}/QUEUE.md` or `Docs/Tracker.json`. Nobody is watching: never ask questions in chat, put them into the Questions section.

How to work (no repo-wide searching):
1. Read the CodeMap index and only the topic file the brief names (`Docs/CodeMap.md` lists the topics), and `{{index}}/README.md`, then only the index rows (`{{index}}/*.tsv`) and source lines you need. For "where is X" questions call `agent/core/scout.ps1 -Q "<question>"` before any Grep/Read sweep and Read with offset/limit for the ranges it returns.
2. Read the item and its note from `Docs/Tracker.json` (Grep for `"id": "$ARGUMENTS"` with context, do not read the whole file). If `{{tasks}}/drafts/$ARGUMENTS.answers.md` exists, read it: those are the owner's answers (a later round overrides an earlier one). If `{{tasks}}/drafts/$ARGUMENTS.comments.md` exists, read it too: those are the owner's free-text comments, one `## <time>` entry each, newest last; they override your earlier draft and the item note. Also read the item note (it can hold timestamped "Note to agent" lines).
   Revisions: N = number of entries in the comments file (0 = first analysis). When N >= 1 start the Understanding section with one line `Revision N: <what you changed because of the comments>` that quotes the newest comment in "double quotes" (shortened to 200 chars); when a comment is not followed, say why in that line. Rewrite the whole draft, do not append.
3. Write `{{tasks}}/drafts/$ARGUMENTS-analysis.md` in exactly this shape:

```
---
flow: ready            (or: needs-answers)
model: haiku           (BUILDER model for the task, haiku|sonnet, from the rules in agent/defaults/model_policy.json; never opus)
model_reason: <one line: which policy rules fired, e.g. "small-fix (5); new-type-or-system did not fire: one helper only">

complexity: simple     (simple|medium|complex; complex = new system, multi-file logic, concurrency, unclear scope)
---
# Analysis $ARGUMENTS: <title>
## Understanding
(what the owner means, 3 lines)
## Where in the code
(files, symbols and line ranges from the index; copy them into the spec's own `## Where in the code`. One lookup per symbol: Grep `{{index}}/agent_symbols.tsv`, `test_symbols.tsv` or `symbols.tsv`; the one-sentence notes are in `{{index}}/agent_notes.tsv`)
## Proposed spec
(ONE fenced block, use four backticks as the fence, containing the spec in the exact format of {{tasks}}/TEMPLATE.md:
 "# Task NNN: name" first line (leave NNN literally), the Status/Depends on/Model/Tracker/Profile/Biome header line with Tracker: $ARGUMENTS,
 Goal, Scope, Where in the code (always filled: one `path:startLine-endLine  why` or `path  Symbol` line per region the builder needs; the brief inlines them), Out of scope, Design, Acceptance criteria with tests, Tests to write, Check in game, Notes)
(close the Proposed spec fence with the same number of backticks you opened it with, on its own line, before the next ## heading)
## Risks
(what could conflict with other open tracker items or running tasks)
## Repro scenario
(kind `fix` and `feature` only; other kinds write "not applicable". ONE fenced json block: the scenario that FAILS on the current code and PASSES once the fix is in. Shape: `{ "id": "$ARGUMENTS", "title": "...", "tracker": "$ARGUMENTS", "tags": [], "steps": [ {"do": "<step>", ...params} ] }`. Use ONLY step names and params listed in `Docs/ScenarioSteps.md`, with the examples there as the pattern; no invented steps, no invented params. If a needed step is missing, write `needs step: <name>, <what it does>` in this section and list it under Risks.)
## Estimate
(haiku or sonnet, minutes)
## Questions
1. <question>? Options: A) <first>; B) <second>; C) <third> (default: B; why: <one line of reasoning>)
2. <question where several answers can be ticked>? Pick any: A) <x>; B) <y>; C) <z> (default: B, C; why: <one line>)
3. <free-text question> (default: <answer>; why: <one line>)
```

Keep it short (task 279): the proposed spec holds the Goal, the exact files with the line of each (`path:start-end`, read them so every path exists and every line is inside the file: a script checks this after you), 3 to 5 acceptance criteria, and nothing else that is not required by the template. Read at most what you need.

Rules:
- `flow: needs-answers` only for a real blocker (the design cannot be decided from the code and the item); start such a question with `Blocker:`. Otherwise `flow: ready` and the Questions section says "none".
- Small card (at most 3 files): decide, write each assumption under `## Assumptions made` in the spec and set `flow: ready`. A question without `Blocker:` on a small card is answered with its default automatically.
- "This may already exist": check the code (index, scout, Read) and say what you found in Understanding; never stop the card to ask it.
- Every question is numbered and ends with `(default: <your recommended answer>; why: <one line of reasoning>)`; the owner sees it as the suggested answer and can send all defaults with one click.
- Prefer a recommended default over a question: when the choice is minor (naming, a small layout or wording detail, a starting value), decide it, write it into the spec and list it under Risks instead of asking.
- Give 2-5 options per question (`Options: A) ...; B) ...`) with the recommended one as the default key. Use `Pick any:` instead of `Options:` when the answers are not exclusive (for example a list of suggested additions); the default may then list several keys (`default: B, C`). Keep a plain `(default: text)` only for real free-text questions. Option texts are short, one line, no `;` inside.
- Question rounds: if the answers file already has 2 rounds, or this is the second analysis, do not ask again: use the defaults, set `flow: ready` and list the defaults you assumed under Risks as "Assumed defaults".
- Balance values are never left open. Pick a sensible starting value, write it in the spec, and list it under Risks as `starting value, owner tunes at the end`. Never write `owner decides`, `TBD`, `???` or a literal `NNN` (except in the first line `# Task NNN:`) in the spec: Approve refuses such a spec. Gameplay rules from `Docs/Vision.md` / `Docs/Status.md` are not invented: ask in Questions with a default.
- Model (the same rules as Select-Model in agent/core/model_policy_lib.ps1): kind `fix` defaults to `model: haiku`, and `model_reason` names the rules that fired. Use sonnet only when a rule says so: `newSystem`, `hardKind` (generator, concurrency, parser, refactor, algorithm), 6+ criteria, 3+ dependencies, unclear scope, or an area raised to sonnet. `newSystem` means a new subsystem only: a new scene or autoload, 3 or more new classes, or a new file format. One new helper class or function is NOT a new system.
- Repro scenario: read `Docs/ScenarioSteps.md` (the generated step catalogue) before writing it. A scenario only checks logic, numbers, events and crashes, never look or feel, so an item about look or feel gets no scenario.
- Profile: a task that touches only agent/, Tools/, Docs/, Tests/ = `Profile: agent` (no engine run; add `Turns: N` for a bigger budget, never a heavier profile just for turns); game tasks use map/ui/gameplay/full.
- Screens (task 280): if the change is visible on screen, add `Screens: <names>` to the spec's header line, naming only the screens the change touches, comma separated, with the names of the screenshot tour's own screen list (an unknown name stops the verify step). A change nobody can see gets no Screens: line and no pictures. Never list every screen.
- Screens names (task 282): write `Screens:` only with names from `ScreenshotPlan.Screens` + `ExtraScreens` (Tests/Integration/ScreenshotPlan.cs). When the touched screen is not in those lists, leave `Screens:` out and say so under Risks (the path check sends a draft with an unknown name back).
- Text-only changes (task 282): for a pure text/label change, add no new test file and no Docs/Tests.md row unless an existing test breaks.
- Depends on (task 282): an independent card gets `Depends on: none`. Never copy the previous card's number or a task that only happens to be running; name a task only when this item needs its result.
- Scope (task 282): `## Scope` lists only the files the builder changes; read-only references go only under `## Where in the code` (the small-card count reads Scope).
- Estimate line and front matter must agree: the Estimate says the same model as `model:` (haiku or sonnet, minutes).
