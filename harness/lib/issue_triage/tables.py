"""Reading and writing GitHub-flavoured Markdown tables.

The guide, the decision record and `explain` all speak in Markdown tables, so the same two functions
serve the comparison with the guide and the output of `explain`. Cells are compared as written; only
the padding around them is ignored.
"""

import re

from operator_docs import FENCE

_SEPARATOR = re.compile(r"^\|(?:\s*:?-{3,}:?\s*\|)+\s*$")
# A pipe inside a cell is written `\|`; any other pipe ends the cell.
_CELL_SPLIT = re.compile(r"(?<!\\)\|")


def split_row(line):
    """Return the cells of one table line, stripped, with `\\|` read as `|`."""
    body = line.strip()
    if not (body.startswith("|") and body.endswith("|")):
        raise ValueError("not a table row: %r" % line)
    return [cell.strip().replace("\\|", "|") for cell in _CELL_SPLIT.split(body)[1:-1]]


def find_tables(text):
    """Return every table of `text` as `(header_cells, rows)`, in document order.

    A table is a header line, a separator line and the consecutive `|` lines that follow. Fenced code
    blocks (``` or ~~~, as `operator_docs` reads them) are skipped, so an example table in a fence is not
    a table of the document.
    """
    tables, lines, fence, i = [], text.split("\n"), "", 0
    while i < len(lines):
        line = lines[i]
        marker = FENCE.match(line)
        if fence:
            # The fence closes on the same character, at least as long, with nothing after it.
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = ""
        elif marker:
            fence = marker[1]
        elif line.startswith("|") and i + 1 < len(lines) and _SEPARATOR.match(lines[i + 1]):
            header, rows, i = split_row(line), [], i + 2
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            tables.append((header, rows))
            continue
        i += 1
    return tables


def find_table(text, header_start):
    """Return `(header, rows)` of the one table whose header begins with `header_start`.

    Raises LookupError when no table or more than one table matches, so a renamed column is a loud
    failure instead of a silently skipped comparison.
    """
    found = [t for t in find_tables(text) if t[0][:len(header_start)] == list(header_start)]
    if len(found) != 1:
        raise LookupError("expected one table with header starting %r, found %d" % (list(header_start), len(found)))
    return found[0]


def render(header, rows):
    """Render a table as Markdown, with a pipe inside a cell escaped."""
    def line(cells):
        return "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"
    return "\n".join([line(header), "|" + "---|" * len(header)] + [line(r) for r in rows])


def plain(cell):
    """A cell without its code-span backticks and padding, for comparing what a reader sees."""
    return cell.replace("`", "").strip()
