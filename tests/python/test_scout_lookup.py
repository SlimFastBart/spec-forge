"""The scout's plain lookup (DECISIONS 100): keywords, aliases, candidates, symbol checks and the lookup itself
(core/scout_lib.ps1, first half). No model; a temporary project with knowledge files and source files."""

from pathlib import Path

from spec_forge.scout import (
    ScoutPaths,
    find_scout_symbol,
    get_scout_aliases,
    get_scout_candidates,
    get_scout_keywords,
    get_scout_near_idents,
    get_scout_score,
    get_scout_symbol_parts,
    invoke_scout_lookup,
)
from spec_forge.scout import (
    check_scout_symbol_near as symbol_near,
)


def make_project(tmp_path: Path) -> tuple[Path, ScoutPaths]:
    paths = ScoutPaths(Path("Docs/Knowledge"), Path("Docs/CodeMap.md"), Path("Docs/CodeMap"))
    (tmp_path / "Docs/Knowledge").mkdir(parents=True)
    (tmp_path / "Docs/CodeMap").mkdir(parents=True)
    return tmp_path, paths


def write(root: Path, rel: str, text: str) -> None:
    file = root / rel
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode("utf-8"))


SRC = (
    "using System;\n"
    "class DamageCalc {\n"
    "    public int Taken(int amount) { return amount; }\n"
    "    public int Armor => 3;\n"
    "}\n"
    "// grenade splash radius is computed here\n"
)


def test_keywords_weigh_identifiers_three_and_plain_words_one() -> None:
    kws = get_scout_keywords("where is the DamageCalc.Taken and grenade_radius computed? ok")
    words = {k.word: (k.weight, k.ident) for k in kws}
    assert words == {"damagecalc.taken": (3, True), "grenade_radius": (3, True)}
    plain = get_scout_keywords("Damage radius splash")
    assert [(k.word, k.weight, k.group) for k in plain] == [("damage", 1, 0), ("radius", 1, 1), ("splash", 1, 2)]
    assert [k.word for k in get_scout_keywords("FooBar Get-Foo abc")] == ["foobar", "get-foo"]
    assert get_scout_keywords("enemy player game where") == []


def test_aliases_add_the_other_terms_of_a_line_in_both_directions(tmp_path: Path) -> None:
    root, paths = make_project(tmp_path)
    write(
        root,
        "Docs/Knowledge/aliases.md",
        "# aliases\ngrenade = granat, granatow, gren\nbad line\n  health = hp, zdrowie\n",
    )
    aliases = get_scout_aliases(root, paths)
    assert aliases == [["grenade", "granat", "granatow", "gren"], ["health", "hp", "zdrowie"]]
    kws = get_scout_keywords("granatow radius", aliases)
    by = {k.word: k for k in kws}
    assert by["granatow"].alias == 0 and by["grenade"].alias == 1 and by["grenade"].group == by["granatow"].group
    assert by["gren"].alias == 1 and by["granat"].alias == 1 and "hp" not in by
    assert get_scout_aliases(root / "none", paths) == []
    prefix = get_scout_keywords("granaty", aliases)  # a Polish word matches an alias by prefix: granat ~ granaty
    assert "grenade" in {k.word for k in prefix}


def test_the_score_adds_the_weights_of_the_keywords_in_the_line() -> None:
    kws = get_scout_keywords("DamageCalc radius")
    assert get_scout_score(kws, "src/a.cs | DamageCalc | radius of damagecalc") == 4
    assert get_scout_score(kws, "nothing here") == 0


def test_candidates_come_from_table_lines_and_the_code_map(tmp_path: Path) -> None:
    root, paths = make_project(tmp_path)
    write(
        root,
        "Docs/Knowledge/combat.md",
        "# Combat\nfile | symbol | meaning | verified at\n"
        "src/Dmg.cs:3 | DamageCalc.Taken | damage after armor (a: 0123abcd) | verified at abc\n"
        "src/Gone.cs | Missing | stale one STALE | verified at abc\n"
        "src/Old.cs | Old.Thing | old thing | verified at abc\n<!-- stale: symbol or file not found, re-check -->\n"
        "free prose about damage without a table\n",
    )
    write(root, "Docs/CodeMap.md", "- `DamageCalc` in src/Dmg.cs handles damage\n- no symbol here src/x.cs\n")
    write(root, "Docs/CodeMap/ui.md", "damage popup: `Popup.Show` in src/Popup.cs\n")
    kws = get_scout_keywords("damage armor")
    got = {(c.file, c.symbol): c for c in get_scout_candidates(root, kws, paths)}
    taken = got[("src/Dmg.cs", "DamageCalc.Taken")]
    assert (taken.table, taken.line, taken.gid, taken.written, taken.marked, taken.line_no) == (
        1,
        3,
        "0123abcd",
        1,
        False,
        3,
    )
    assert taken.score == 2.5 and taken.exact == 0
    assert ("src/Gone.cs", "Missing") not in got  # no keyword in that line: not a candidate at all
    assert ("src/Old.cs", "Old.Thing") not in got
    old = {(c.file, c.symbol): c for c in get_scout_candidates(root, get_scout_keywords("thing"), paths)}
    assert old[("src/Old.cs", "Old.Thing")].marked is True  # a stale comment right under it
    mapped = got[("src/Dmg.cs", "DamageCalc")]
    assert (mapped.table, mapped.line, mapped.written) == (0, 0, 0) and mapped.meaning.startswith(
        "- `DamageCalc` in src"
    )
    assert ("src/Popup.cs", "Popup.Show") in got


def test_symbol_parts_follow_the_first_token_only() -> None:
    assert get_scout_symbol_parts("`DamageCalc.Taken(x)`") == {
        "member": "Taken",
        "lead": "DamageCalc",
        "class": "DamageCalc",
    }
    assert get_scout_symbol_parts("New-JobBrief") == {"member": "New-JobBrief", "lead": "New-JobBrief", "class": ""}
    assert get_scout_symbol_parts("a/b::Name")["member"] == "Name"
    assert get_scout_symbol_parts("(odd)") == {"member": "", "lead": "", "class": ""}


def test_finding_a_symbol_tries_the_whole_symbol_then_the_member_then_the_class(tmp_path: Path) -> None:
    root, _ = make_project(tmp_path)
    write(root, "src/Dmg.cs", SRC)
    assert find_scout_symbol(root, "src/Dmg.cs", "DamageCalc.Taken") == 3  # then the member as a whole word
    assert find_scout_symbol(root, "src/Dmg.cs", "damagecalc") == 2  # the whole symbol, any case
    assert find_scout_symbol(root, "src/Dmg.cs", "Armo") == 4  # the whole symbol is a substring match
    assert find_scout_symbol(root, "src/Dmg.cs", "Armoz") == 0
    assert find_scout_symbol(root, "src/Dmg.cs", "Foo.Armor") == 4
    assert find_scout_symbol(root, "src/Nope.cs", "X") == 0
    cache: dict[str, list[str]] = {}
    assert find_scout_symbol(root, "src/Dmg.cs", "Armor", cache) == 4 and len(cache) == 1


def test_near_identifiers_and_the_near_check(tmp_path: Path) -> None:
    ids = get_scout_near_idents("Enemy.Die (xp drop)", "gives `XpDrop` and SpawnLoot (a: 01234567) (q: why)")
    assert ids[:2] == ["Die", "Enemy"] and "XpDrop" in ids and "SpawnLoot" in ids
    root, _ = make_project(tmp_path)
    write(root, "src/Dmg.cs", "\n" * 100 + "int Taken() {}\n" + "\n" * 100)
    assert symbol_near(root, "src/Dmg.cs", "DamageCalc.Taken", 101) is True
    assert symbol_near(root, "src/Dmg.cs", "DamageCalc.Taken", 10) is False  # too far from the stored line
    assert symbol_near(root, "src/Dmg.cs", "DamageCalc.Taken", 0) is True  # nothing stored: nothing to check
    assert symbol_near(root, "src/Missing.cs", "DamageCalc.Taken", 5) is False


def knowledge(root: Path, lines: str) -> None:
    write(root, "Docs/Knowledge/kb.md", "# kb\nfile | symbol | meaning | verified at\n" + lines)


def test_a_lookup_serves_a_verified_entry_with_the_line_found_now(tmp_path: Path) -> None:
    root, paths = make_project(tmp_path)
    write(root, "src/Dmg.cs", SRC)
    knowledge(root, "src/Dmg.cs:1 | DamageCalc.Taken | damage taken after armor | verified at abc\n")
    got = invoke_scout_lookup(root, "where is DamageCalc.Taken damage computed", paths)
    assert got.hits == ["src/Dmg.cs:3 | DamageCalc.Taken | damage taken after armor"]
    assert got.stale == [] and got.total >= 3


def test_a_lookup_needs_two_distinct_keywords_or_a_rare_one(tmp_path: Path) -> None:
    root, paths = make_project(tmp_path)
    write(root, "src/Dmg.cs", SRC)
    rows = "".join(
        f"src/Dmg.cs:3 | {sym} | armor value taken | verified at abc\n"
        for sym in ("Armor", "Taken", "DamageCalc", "amount")
    )
    knowledge(root, rows)
    assert invoke_scout_lookup(root, "armor", paths).hits == []  # one common word (in 4 lines) is no answer
    three = invoke_scout_lookup(root, "armor value taken", paths)
    assert len(three.hits) == 4 and all(h.startswith("src/Dmg.cs:") for h in three.hits)
    assert invoke_scout_lookup(root, "", paths).hits == []
    rare = invoke_scout_lookup(root, "DamageCalc", paths)  # an identifier is a rare keyword on its own
    assert [h.split(" | ")[1] for h in rare.hits] == ["DamageCalc"]


def test_an_entry_whose_symbol_is_gone_is_stale_not_served(tmp_path: Path) -> None:
    root, paths = make_project(tmp_path)
    write(root, "src/Dmg.cs", SRC)
    knowledge(root, "src/Dmg.cs:3 | Ghost.Vanished | vanished damage ghost entry | verified at abc\n")
    got = invoke_scout_lookup(root, "Ghost.Vanished vanished damage", paths)
    assert got.hits == [] and [(e.file, e.symbol) for e in got.stale] == [("src/Dmg.cs", "Ghost.Vanished")]


def test_junk_entries_are_only_labelled_when_nothing_live_matches(tmp_path: Path) -> None:
    root, paths = make_project(tmp_path)
    write(root, "src/Dmg.cs", SRC)
    knowledge(root, "src/Dmg.cs:3 | DamageCalc.Taken | damage taken, STALE | verified at abc\n")
    got = invoke_scout_lookup(root, "DamageCalc.Taken damage", paths)
    assert got.hits == [] and got.stale_hits == ["stale: src/Dmg.cs:3 | DamageCalc.Taken"]


def test_a_hit_brings_the_whole_group_it_was_written_with(tmp_path: Path) -> None:
    root, paths = make_project(tmp_path)
    write(root, "src/Dmg.cs", SRC)
    knowledge(
        root,
        "src/Dmg.cs:3 | DamageCalc.Taken | damage taken (a: aaaaaaaa) (q: where is damage taken) [kw: damage, taken]"
        " | verified at x\n"
        "src/Dmg.cs:4 | Armor | the armor value (a: aaaaaaaa) (q: where is damage taken) | verified at x\n",
    )
    got = invoke_scout_lookup(root, "damage taken calc", paths)
    assert [h.split(" | ")[1] for h in got.hits] == ["DamageCalc.Taken", "Armor"]
