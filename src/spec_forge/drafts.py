"""Draft parsing and the flow of an idea (DECISIONS 043).

Pure functions on text, ported from core/dispatch_lib.ps1: Get-Slug, Get-DraftFlow, Get-DraftSection,
Get-DraftSpecResult, Get-DraftQuestions, Get-DraftEstimate, Test-AutoAllowed, Get-NextFlow and
Get-FlowEventForVerdict. Regexes that were case-insensitive in PowerShell stay case-insensitive here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_FENCE_OPEN = re.compile(r"^(`{3,})")
_HEADING = re.compile(r"^##\s+(.*?)\s*$")
_DRAFT_HEADING = re.compile(r"^##\s+(Understanding|Proposed spec|Risks|Repro scenario|Estimate|Questions|Usage)\b")
_FLOW = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.DOTALL)
_FLOW_LINE = re.compile(r"(?m)^flow:\s*(ready|needs-answers)\s*$")
_QUESTION = re.compile(r"^\s*(\d+)[.)]\s+(.*\S)\s*$")
_DEFAULT = re.compile(r"(?i)[(\[]?\s*(?:recommended\s+)?default:\s*(.*?)[)\]]?\s*$")
_WHY = re.compile(r"(?i)\s*;\s*why:\s*(.*)$")
_OPTIONS = re.compile(r"(?i)\s*\b(Options|Pick any):\s*(.*)$")
_OPTION = re.compile(r"^([A-Za-z0-9])\)\s*(.*?)\s*$")
_ESTIMATE = re.compile(r"(?i)\b(haiku|sonnet)\b")

_NEXT = {
    ("idea", "send"): "analysing",
    ("ready", "send"): "analysing",
    ("needs-answers", "send"): "analysing",
    ("analysing", "ready"): "ready",
    ("analysing", "questions"): "needs-answers",
    ("analysing", "failed"): "idea",
    ("needs-answers", "answers"): "analysing",
    ("ready", "approve"): "queued",
    ("queued", "start"): "running",
    ("ready", "start"): "running",
    ("idea", "start"): "running",
    ("running", "green"): "done",
    ("running", "needs-eyes"): "review",
    ("running", "red"): "ready",
    ("review", "ok"): "done",
    ("review", "redo"): "running",
}


@dataclass(frozen=True)
class Option:
    key: str
    text: str


@dataclass(frozen=True)
class Question:
    n: int
    q: str
    options: tuple[Option, ...]
    default: str
    multi: bool
    why: str


def slug(title: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if len(text) > 40:
        text = text[:40].strip("-")
    return text or "task"


def draft_flow(text: str) -> str:
    match = _FLOW.match(text)
    if match is not None:
        found = _FLOW_LINE.search(match.group(1))
        if found is not None:
            return found.group(1)
    return ""


def draft_section(text: str, name: str, tolerant: bool = False) -> str:
    """Text under '## <name>' up to the next '## ' heading. Code fences are respected. A fence still open at the
    end is read again tolerantly, so it ends at the next draft-level heading."""
    out: list[str] = []
    inside = False
    fence = ""
    for line in re.split(r"\r?\n", text):
        if fence and tolerant and _DRAFT_HEADING.match(line):
            fence = ""
        if fence:
            if re.match(rf"^{re.escape(fence)}\s*$", line):
                fence = ""
        else:
            opened = _FENCE_OPEN.match(line)
            heading = _HEADING.match(line)
            if opened is not None:
                fence = opened.group(1)
            elif heading is not None:
                if inside:
                    break
                if heading.group(1).lower().startswith(name.lower()):
                    inside = True
                    continue
        if inside:
            out.append(line)
    if fence and not tolerant:
        return draft_section(text, name, tolerant=True)
    return "\n".join(out).strip()


def draft_spec_result(text: str) -> tuple[str, str]:
    """The spec inside '## Proposed spec': (spec, error). Error is '' when there is exactly one block (or
    the longest-fence blocks are exactly one)."""
    blocks: list[tuple[int, str]] = []
    fence = ""
    current: list[str] = []
    for line in re.split(r"\r?\n", draft_section(text, "Proposed spec")):
        if fence:
            if re.match(rf"^{re.escape(fence)}\s*$", line):
                blocks.append((len(fence), "\n".join(current)))
                fence = ""
            else:
                current.append(line)
        else:
            opened = _FENCE_OPEN.match(line)
            if opened is not None:
                fence = opened.group(1)
                current = []
    if fence:
        blocks.append((len(fence), "\n".join(current)))
    long_blocks = [block for block in blocks if block[0] >= 4]
    if long_blocks:
        blocks = long_blocks
    if not blocks:
        return "", "draft has no proposed spec"
    if len(blocks) > 1:
        return "", "draft has two spec blocks"
    return blocks[0][1], ""


def draft_spec(text: str) -> str:
    return draft_spec_result(text)[0]


def draft_questions(text: str) -> list[Question]:
    questions: list[Question] = []
    for line in draft_section(text, "Questions").splitlines():
        numbered = _QUESTION.match(line)
        if numbered is None:
            continue
        number = int(numbered.group(1))
        body = numbered.group(2)
        default = ""
        why = ""
        options: list[Option] = []
        multi = False
        found_default = _DEFAULT.search(body)
        if found_default is not None:
            default = found_default.group(1).strip()
            body = body[: found_default.start()].strip()
        found_why = _WHY.search(default)
        if found_why is not None:
            why = found_why.group(1).strip()
            default = default[: found_why.start()].strip()
        found_options = _OPTIONS.search(body)
        if found_options is not None:
            multi = found_options.group(1).lower() == "pick any"
            for part in re.split(r";\s*(?=[A-Za-z0-9]\))", found_options.group(2)):
                option = _OPTION.match(part.strip())
                if option is not None:
                    options.append(Option(option.group(1), option.group(2)))
            if options:
                body = body[: found_options.start()].strip()
            else:
                multi = False
        questions.append(Question(number, body, tuple(options), default, multi, why))
    return questions


def draft_estimate(text: str) -> str:
    found = _ESTIMATE.search(draft_section(text, "Estimate"))
    return found.group(1).lower() if found is not None else ""


def auto_allowed(priority: str, kind: str, draft: str) -> bool:
    """Auto send only for P2 and P3 fixes and docs, with no questions and a haiku estimate."""
    rank = int(priority[1]) if re.fullmatch(r"P[0-3]", priority) else 2
    if rank < 2:
        return False
    if kind not in ("fix", "docs"):
        return False
    if draft_questions(draft):
        return False
    return draft_estimate(draft) == "haiku"


def next_flow(flow: str, event: str) -> str:
    """The flow after an event, or '' when the event is not allowed from it. An empty flow counts as idea."""
    return _NEXT.get((flow or "idea", event), "")


def flow_event_for_verdict(verdict: str) -> str:
    return {"GREEN": "green", "NEEDS-EYES": "needs-eyes", "RED": "red"}.get(verdict, "")
