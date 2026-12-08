> The rules below are implemented in `src/spec_forge/model_policy.py` and `defaults/model_policy.json`; names of PowerShell functions refer to the original on `archive/powershell-core`.

# Model policy

Every coding job runs on the dashboard setting "Coding model" (task 621; stored as `ceiling`, default opus): `Select-BuilderModel` returns it for every spec whatever the header `Model:` says, the fast lane, the reviewer, the verifier and an empty `testAuthor.model` use it too; only the limit guard drops Opus to Sonnet near the limits (Docs/Automation.md "Coding model", tests `ModelCeilingTests.cs`, `OpusEverywhere621Tests.cs`). The rules below now drive only the analyzer pick and the kept, unused `Select-PolicyBuilderModel`. Data: `agent/defaults/model_policy.json` (rules with weights, thresholds, `areaDefaults`, `sonnetShareTarget` 40). Code: pure functions in `agent/core/model_policy_lib.ps1`, tests `Tests/original.Tests/ModelPolicyTests.cs`.

## Which model builds a task (`Select-Model`)
Each rule that fires adds its weight to its model. Haiku only when its score beats Sonnet's; a tie or no rule = Sonnet.
- Haiku rules: kind docs/art/data (3), constants/strings/resources only (3), tests only (3), tracker/docs/report update (3), at most 2 files and no new public type (2), UI layout tweak (2), `small-fix` (5): kind fix, at most 5 criteria, at most 2 dependencies, and not `newSystem`, `hardKind` or `unclear`.
- Sonnet rules: `newSystem` (6), generator / concurrency / parser / cross-cutting refactor / algorithm (6), `Depends on` 3+ tasks (5), 6+ criteria (4), area raised by history (5), unclear scope (4).
- `newSystem` means a new subsystem only: a new scene or autoload, 3 or more new classes, or a new file format. A single new helper class or function (`newType`) does NOT fire it, so a one-line fix that adds one helper runs on Haiku (task 035, tracker c05).
- Thresholds (`maxFilesHaiku` 2, `maxCriteriaSmallFix` 5, `maxDepsSmallFix` 2, `minCriteriaSonnet` 6, `minDepsSonnet` 3, `featureNoteMax` 300, `escalationsToRaiseArea` 2, `probeMinutes` 10) exist only in the JSON.

## Analysis runs (`Select-AnalyzeModel`)
`analyze-<id>`: kinds fix/docs/art on Haiku; feature on Sonnet unless the note is under 300 chars and the policy says simple. The analyst writes `model`, `model_reason`, `complexity` into the draft front matter (`model` = the BUILDER model). A Haiku analysis that says `complexity: complex` is re-run once on Sonnet (noted in `model_reason`). Approve copies `model` into the spec header `Model:`; the Drafts tab shows it with the reason and a switch (haiku, sonnet or opus since task 116; the analyst's pick stays in `policy_model`), flips go to `Docs/Reports/model_flips.log`.

## Escalation (`Get-EscalationDecision`, `Get-AreaRaises`)
A Haiku RED escalates to Sonnet once, unless the report says `Cause: spec|dependency|environment` (the builder writes that line; a few phrases are recognised too): then the task goes back to the maintainer/draft. Two escalations in the same tracker area (`Docs/Reports/model_history.tsv`) set that area to Sonnet in `areaDefaults` (log `Docs/Reports/model_policy.log`); nothing ever lowers it. The fix rounds of one session keep the model.

## Limit guard probe
A blocking limit sample older than 10 minutes, or written before the watcher started, is only a hint: the watcher runs ONE probe (a queued Haiku analysis, else a tiny `claude -p ok` on Haiku, log `run-probe.log`) and trusts the fresh `rate_limit_event`. Status line and notification say `probing`. A rejected probe (fresh 100 %) blocks until `resetsAt` as before.

## Scout (no searching by Sonnet)
`agent/core/scout.ps1 -Q "<question>"` (Haiku, read-only except `Docs/Knowledge/`) answers from `Docs/Knowledge/*.md` first and writes new findings back; the watcher calls `-Refresh <files>` after every task. Sonnet builders run with Grep, Glob, `grep`, `rg`, `find` blocked and may `Read` only files the scout named or the spec lists (Edit needs a read first). Haiku tasks may still search. Calls: `Docs/Reports/scout_calls.tsv`.
