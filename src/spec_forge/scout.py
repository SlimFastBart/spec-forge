"""The scout's plain lookup, no model (DECISIONS 100).

Port of the first half of core/scout_lib.ps1. Keywords of a question are scored against every
`file | symbol | meaning | verified at` line of the knowledge files and the backticked symbols of the code map. A hit
counts only while its file exists and its symbol is still in it; the answer carries the line number found NOW.
Hit rule: an entry is a knowledge answer when its score reaches min(threshold, question weight) and it matches at least
two distinct question keywords (a keyword and its aliases count once) or one rare keyword (an identifier, or a word
found in at most three candidate lines). Stop words are never keywords. Folders are arguments (ScoutPaths); the file
cache of one lookup is an argument too, not a global.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

SCOUT_THRESHOLD = 3
SCOUT_MIN_DISTINCT = 2
SCOUT_RARE_LINES = 3
SCOUT_STOP = (
    "where what which does live lives defined that this with from into there about find show tell code file function "
    "gdzie jest znajduje jak czy enemy enemies wrog wroga wrogowie player gracz gracza game when used uses called "
    "computed handled happens kiedy jaki jaka jakie plik"
).split()
SCOUT_JUNK = re.compile(r"STALE|NOT FOUND|not found|does not exist|nie istnieje|nie znaleziono|none found")

_TABLE_PATH = re.compile(r"[\w./\\-]+(:\d+(-\d+)?)?")
_SYMBOL_ID = r"[A-Za-z_][\w-]*"


@dataclass(frozen=True)
class ScoutPaths:
    """Where the knowledge lives, relative to the project root."""

    knowledge: Path
    codemap: Path
    codemap_dir: Path
    reports: Path = Path("Docs/Reports")
    index: Path = Path("Docs/Index")


@dataclass(frozen=True)
class Keyword:
    word: str
    weight: int
    alias: int
    group: int
    ident: bool


@dataclass
class Entry:
    file: str
    symbol: str
    meaning: str
    table: int
    line: int
    gid: str
    written: int
    marked: bool = False
    lc: str = ""
    src: str = ""
    line_no: int = 0
    score: float = 0.0
    exact: int = 0
    found: int = 0


@dataclass
class LookupResult:
    hits: list[str] = field(default_factory=list)
    stale: list[Entry] = field(default_factory=list)
    stale_hits: list[str] = field(default_factory=list)
    total: int = 0
    keywords: list[Keyword] = field(default_factory=list)


FileCache = dict[str, list[str]]


def _split_lines(text: str) -> list[str]:
    lines = re.split(r"\r\n|\n|\r", text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def read_lines(path: Path) -> list[str]:
    return _split_lines(path.read_text(encoding="utf-8-sig", errors="replace"))


def get_scout_aliases(root: Path, paths: ScoutPaths) -> list[list[str]]:
    """Knowledge/aliases.md, one line per concept `english = polish terms, abbreviations`: lowercase term lists."""
    file = root / paths.knowledge / "aliases.md"
    out: list[list[str]] = []
    if not file.exists():
        return out
    for line in read_lines(file):
        found = re.match(r"^\s*([^=#|]+?)\s*=\s*([^=|]+)$", line)
        if found:
            terms = [t.strip().lower() for t in (found.group(1) + "," + found.group(2)).split(",")]
            out.append([t for t in terms if t])
    return out


def get_scout_keywords(question: str, aliases: Sequence[Sequence[str]] = ()) -> list[Keyword]:
    """Identifiers (Get-Foo, snake_case, a.b, FooBar) weigh 3, plain words of 4+ letters weigh 1. With aliases every
    keyword also adds the other terms of its alias lines (weight 1, alias=1; a Polish word matches by prefix)."""
    seen: set[str] = set()
    out: list[Keyword] = []
    for found in re.finditer(r"[\w$.:/-]+", question):
        word = found.group().strip(".:-/?,")
        if len(word) < 4:
            continue
        key = word.lower()
        if key in SCOUT_STOP or key in seen:
            continue
        seen.add(key)
        ident = re.search(r"[-_.:/$]", word) is not None or re.search(r"[a-z][A-Z]", word) is not None
        out.append(Keyword(key, 3 if ident else 1, 0, len(out), ident))
    base = list(out)
    for group in aliases:
        hit = -1
        for keyword in base:
            for term in group:
                if len(term) >= 4 and (
                    keyword.word == term or keyword.word.startswith(term) or term.startswith(keyword.word)
                ):
                    hit = keyword.group
        if hit < 0:
            continue
        for term in group:
            if len(term) >= 3 and term not in seen and term not in SCOUT_STOP:
                seen.add(term)
                out.append(Keyword(term, 1, 1, hit, False))
    return out


def get_scout_score(keywords: Sequence[Keyword], text: str) -> int:
    lowered = text.lower()
    return sum(k.weight for k in keywords if k.word in lowered)


def get_scout_candidates(root: Path, keywords: Sequence[Keyword], paths: ScoutPaths) -> list[Entry]:
    """Candidate entries: table lines `file[:n] | symbol | meaning | verified at x` of the knowledge files, and lines of
    the code map files that name a source file and a backticked symbol."""
    files: list[Path] = sorted((root / paths.knowledge).glob("*.md")) if (root / paths.knowledge).is_dir() else []
    maps: set[Path] = set()
    if (root / paths.codemap).is_file():
        files.append(root / paths.codemap)
        maps.add(root / paths.codemap)
    if (root / paths.codemap_dir).is_dir():
        extra = sorted((root / paths.codemap_dir).glob("*.md"))
        files += extra
        maps.update(extra)
    result: list[Entry] = []
    for file in files:
        all_lines = read_lines(file)
        for number, line in enumerate(all_lines, start=1):
            score = get_scout_score(keywords, line)
            if score <= 0 and "(a: " not in line:
                continue  # group members are kept at score 0: the lookup serves the whole group
            entry: Entry | None = None
            parts = line.split(" | ")
            if len(parts) >= 3 and _TABLE_PATH.fullmatch(parts[0]) and parts[0] != "file":
                start = re.search(r":(\d+)", parts[0])
                gid = re.search(r"\(a: ([0-9a-f]{8})\)", line)
                entry = Entry(
                    file=re.sub(r":\d+(-\d+)?$", "", parts[0]),
                    symbol=parts[1].strip(),
                    meaning=parts[2].strip(),
                    table=1,
                    line=int(start.group(1)) if start else 0,
                    gid=gid.group(1) if gid else "",
                    written=int("(a: " in line or "(q: " in line),
                )
            elif file in maps:
                source = re.search(r"[\w./-]+\.(ps1|cs|md|json|tsv|tscn|tres|gd)\b", line)
                symbol = re.search(r"`([^`]+)`", line)
                if source and symbol:
                    entry = Entry(source.group(), symbol.group(1), re.sub(r"\s+", " ", line.strip()), 0, 0, "", 0)
            if entry is None:
                continue
            nxt = all_lines[number] if number < len(all_lines) else ""
            entry.marked = SCOUT_JUNK.search(line) is not None or (
                number < len(all_lines) and nxt.lower().startswith("<!-- stale")
            )
            entry.lc = line.lower()
            entry.src = str(file)
            entry.line_no = number
            entry.score = score + entry.table * 0.5
            entry.exact = int(any(k.word == entry.symbol.lower() for k in keywords))
            result.append(entry)
    return result


def _file_lines(path: Path, cache: FileCache | None) -> list[str]:
    key = str(path)
    if cache is not None and key in cache:
        return cache[key]
    lines = _split_lines(path.read_text(encoding="utf-8", errors="replace"))
    if cache is not None:
        cache[key] = lines
    return lines


def _last_ident(text: str) -> str:
    found = re.findall(_SYMBOL_ID, text)
    return found[-1].rstrip("-") if found else ""


def get_scout_symbol_parts(symbol: str) -> dict[str, str]:
    """Identifier parts of a symbol column, from its first token only: `DamageCalc.Taken(x)` -> member Taken, lead
    DamageCalc, class DamageCalc; `New-JobBrief` -> all New-JobBrief, class ''; `a/b::Name` -> member Name."""
    text = symbol.replace("`", "").strip()
    head_match = re.match(r"[$\w:./-]+", text)
    head = head_match.group().rstrip(".:/-") if head_match else ""
    if not head:
        head = text.split("(")[0]
    parts = [p for p in re.split(r"\.|::|/", head) if p.strip()]
    lead = re.match(_SYMBOL_ID, head)
    return {
        "member": _last_ident(parts[-1]) if parts else "",
        "lead": lead.group().rstrip("-") if lead else "",
        "class": _last_ident(parts[-2]) if len(parts) >= 2 else "",
    }


def find_scout_symbol(root: Path, file: str, symbol: str, cache: FileCache | None = None) -> int:
    """Line number of the symbol in its file now; 0 when the file or symbol is gone. First match wins: the whole symbol
    (any case), the member name as a whole word (case-sensitive), the leading token (any case), the class part as a
    whole word."""
    path = root / file
    if not path.is_file():
        return 0
    lines = _file_lines(path, cache)
    parts = get_scout_symbol_parts(symbol)
    lead = re.match(r"^[$\w:.-]+", symbol)
    for text, whole in (
        (symbol, False),
        (parts["member"], True),
        (lead.group() if lead else "", False),
        (parts["class"], True),
    ):
        if not text:
            continue
        pattern = re.compile(r"(?<![\w-])" + re.escape(text) + r"(?![\w-])") if whole else None
        lowered = text.lower()
        for index, line in enumerate(lines):
            if (pattern.search(line) is not None) if pattern else (lowered in line.lower()):
                return index + 1
    return 0


def _is_id(token: str) -> bool:
    return len(token) >= 4 and (
        re.search(r"[a-z][A-Z]|^[A-Z][a-z0-9]+[A-Z]", token) is not None
        or re.match(r"^[A-Za-z]+-[A-Za-z]", token) is not None
        or re.search(r"[A-Za-z]_[A-Za-z]", token) is not None
    )


def get_scout_near_idents(symbol: str, meaning: str) -> list[str]:
    """Identifiers the near check looks for: member, leading identifier, every CamelCase / Verb-Noun / snake_case token
    (4+ chars) of the symbol column without its parentheses, and the first 3 backticked or CamelCase tokens of the
    meaning (write-back tails `(a: `, `(q: `, `[kw: ` dropped)."""
    parts = get_scout_symbol_parts(symbol)
    ids = [parts["member"], parts["lead"]]
    for found in re.finditer(_SYMBOL_ID, re.sub(r"\([^)]*\)", " ", symbol.replace("`", ""))):
        token = found.group().rstrip("-")
        if _is_id(token):
            ids.append(token)
    text = re.sub(r"\s*\[kw: .*$", "", re.sub(r"\s*\((a|q): .*$", "", meaning))
    from_meaning: list[str] = []
    for found in re.finditer(r"`([^`]+)`|" + _SYMBOL_ID, text):
        if len(from_meaning) >= 3:
            break
        if found.group(1) is not None:
            for inner in re.finditer(_SYMBOL_ID, found.group(1)):
                if len(inner.group()) >= 4 and len(from_meaning) < 3:
                    from_meaning.append(inner.group().rstrip("-"))
        elif _is_id(found.group().rstrip("-")):
            from_meaning.append(found.group().rstrip("-"))
    unique: list[str] = []
    for token in ids + from_meaning:
        if token and token not in unique:
            unique.append(token)
    return unique


def check_scout_symbol_near(
    root: Path, file: str, symbol: str, line: int, meaning: str = "", cache: FileCache | None = None
) -> bool:
    """Plain text check that an identifier of the entry stands within +-40 lines of the stored line. No stored line or
    no identifier = nothing to check."""
    ids = get_scout_near_idents(symbol, meaning)
    if line <= 0 or not ids:
        return True
    path = root / file
    if not path.is_file():
        return False
    lines = _file_lines(path, cache)
    low = max(0, line - 41)
    high = min(len(lines) - 1, line + 39)
    return any(token.lower() in lines[i].lower() for i in range(low, high + 1) for token in ids)


def invoke_scout_lookup(root: Path, question: str, paths: ScoutPaths) -> LookupResult:
    """The lookup: hits are answer lines `file:line | symbol | meaning`; stale are entries whose symbol is gone;
    stale_hits label junk-marked entries when nothing live matches; total is the weight of the keywords. hits is empty
    when the best score is below the threshold."""
    keywords = get_scout_keywords(question, get_scout_aliases(root, paths))
    result = LookupResult(total=sum(k.weight for k in keywords if not k.alias), keywords=keywords)
    if not keywords:
        return result
    need = min(SCOUT_THRESHOLD, result.total)
    cache: FileCache = {}
    candidates = get_scout_candidates(root, keywords, paths)
    counts = {k.word: sum(1 for c in candidates if k.word in c.lc) for k in keywords}
    plain = [k for k in keywords if not k.alias]
    for entry in candidates:
        if entry.written:  # a written entry matches only on non-alias keywords
            entry.score = get_scout_score(plain, entry.lc) + entry.table * 0.5
    good: list[Entry] = []
    marked: list[Entry] = []
    seen: set[str] = set()
    ordered = sorted(candidates, key=lambda e: (-e.score, e.written, -e.exact, -e.table, -e.line_no))
    for entry in ordered:
        if entry.score < need or entry.score <= 0:
            continue
        groups: set[int] = set()
        rare = False
        for keyword in plain if entry.written else keywords:
            if keyword.word in entry.lc:
                groups.add(keyword.group)
                if keyword.ident or (
                    not entry.written and not keyword.alias and counts[keyword.word] <= SCOUT_RARE_LINES
                ):
                    rare = True
        if len(groups) < SCOUT_MIN_DISTINCT and not rare:
            continue
        found = find_scout_symbol(root, entry.file, entry.symbol, cache)
        if found == 0 or not check_scout_symbol_near(root, entry.file, entry.symbol, entry.line, entry.meaning, cache):
            result.stale.append(entry)  # verified in code before it is served
            continue
        key = f"{entry.file}|{entry.symbol}"
        if key in seen:
            continue
        seen.add(key)
        entry.found = found
        (marked if entry.marked else good).append(entry)
    if not good:
        result.stale_hits = [f"stale: {e.file}:{e.found} | {e.symbol}" for e in marked[:5]]
        return result
    top = good[0].score
    near = [e for e in good if e.score >= top * 0.6]
    selected = near[:5] + [e for e in near[5:] if e.score == top][:3]  # at most 5 unless several tie
    have = {f"{e.src}|{e.line_no}" for e in selected}
    for entry in list(selected):
        if not entry.gid:
            continue
        for member in sorted(
            (c for c in candidates if c.gid == entry.gid and c.src == entry.src), key=lambda c: c.line_no
        ):
            if f"{member.src}|{member.line_no}" in have or member.marked:
                continue
            found = find_scout_symbol(root, member.file, member.symbol, cache)
            if found == 0 or not check_scout_symbol_near(
                root, member.file, member.symbol, member.line, member.meaning, cache
            ):
                result.stale.append(member)
                continue
            member.found = found
            have.add(f"{member.src}|{member.line_no}")
            selected.append(member)
    for entry in selected:
        meaning = re.sub(r"\s*\|.*$", "", entry.meaning)[:160]
        result.hits.append(f"{entry.file}:{entry.found} | {entry.symbol} | {meaning}")
    return result


def knowledge_files(root: Path, paths: ScoutPaths) -> Mapping[str, Path]:
    """The knowledge files by name (used by the second half of the scout)."""
    folder = root / paths.knowledge
    return {p.name: p for p in sorted(folder.glob("*.md"))} if folder.is_dir() else {}
