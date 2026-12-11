"""Comparison of the operator guide's tables with the core constants (ADR D1).

`compare` is what `./dev check` runs: the guide is normative for what a repository sees, the constants
are what the code uses, and a difference between them is a defect on one side. It reads the guide's
state table (section 1) and variable table (section 4.2), whole rows, so a reworded headline, a changed
default or bound, a missing or extra row all fail. The guide's prose columns ("When") are not compared.
"""

from . import limits, tables, vocabulary

STATE_HEADER = ("State", "Headline starts with", "When", "Who acts")
VARIABLE_HEADER = limits.VARIABLE_COLUMNS


def _compare_table(text, header, core, columns, noun, findings):
    """Compare one guide table with the core rows.

    `core` maps each row's key (its first cell, without backticks) to the core object; `columns` lists
    `(label, column index in the guide, getter of the core value)`. Reports each missing row, each extra
    row and each differing cell, and a table that cannot be found.
    """
    try:
        rows = tables.find_table(text, header)[1]
    except (LookupError, ValueError) as exc:
        findings.append(str(exc))
        return
    guide = {}
    for row in rows:
        if len(row) != len(header):
            findings.append("guide %s table row %r has %d cells, expected %d" % (noun, row[0], len(row), len(header)))
        elif tables.plain(row[0]) in guide:
            findings.append("guide %s table lists %s twice" % (noun, tables.plain(row[0])))
        else:
            guide[tables.plain(row[0])] = row
    for name in sorted(core.keys() - guide.keys()):
        findings.append("guide %s table lacks %s" % (noun, name))
    for name in sorted(guide.keys() - core.keys()):
        findings.append("guide %s table has %s, which is not a core %s" % (noun, name, noun))
    for name in sorted(core.keys() & guide.keys()):
        for label, index, getter in columns:
            got, want = guide[name][index].strip(), getter(core[name])
            if tables.plain(got) != tables.plain(want):
                findings.append("guide %s %s: %s is %r, the core constant is %r" % (noun, name, label, tables.plain(got), tables.plain(want)))


def compare(text):
    """Return one line per difference between the guide `text` and the core constants; empty when equal."""
    findings = []
    _compare_table(text, STATE_HEADER, {s.name: s for s in vocabulary.STATES},
                   (("headline", 1, lambda s: s.headline_start), ("who acts", 3, lambda s: s.who_acts)),
                   "state", findings)
    _compare_table(text, VARIABLE_HEADER, {v.name: v for v in limits.VARIABLES},
                   (("what it limits", 1, lambda v: v.meaning), ("default", 2, limits.default_text),
                    ("bounds", 3, limits.bounds_text)), "variable", findings)
    return findings
