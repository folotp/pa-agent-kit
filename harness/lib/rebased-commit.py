"""Decide whether two commits are one commit before and after a rebase that changed its context.

Usage: rebased-commit.py PARENT COMMIT OTHER_PARENT OTHER_COMMIT   (full commit IDs)

Exit 0 only when all of this holds; any doubt or error exits 1 (issue #357):

- the author and author date are the same: a rebase keeps both;
- both commits change the same paths, with the same kind of change and file modes;
- each file is changed identically (same blobs), or has the same hunks in the same order, where a
  hunk is its exact removed and added lines, whitespace included;
- each of those hunks has a place that the text alone settles. The removed lines occur once in each
  parent's file; an insertion follows or precedes the same line, which occurs once in each. Line
  numbers and diff alignment prove nothing here: a file with repeated sections can receive the same
  lines in another section;
- what separates the two parents' files is exactly what separates the two commits' files, as hunks
  in order. A line that is unique in each parent, but in two different sections, fails here.

This compares one pair of commits. The caller pairs every commit of the two histories in order, so
that a local-only change followed by its revert has no counterpart.
"""

import re
import subprocess
import sys

HUNK = re.compile(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
REGULAR_FILES = {b"100644", b"100755"}


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], stderr=subprocess.DEVNULL)


def author(commit):
    return git("show", "-s", "--no-show-signature", "--date=raw", "--format=%an <%ae> %ad", commit)


def changes(parent, commit):
    """Map each changed path to ((old mode, new mode, status), old blob, new blob)."""
    fields = git("diff-tree", "-r", "-z", "--raw", "--no-abbrev", "--no-renames", "--no-relative",
                 "--ignore-submodules=none", parent, commit).split(b"\0")[:-1]
    result = {}
    for record, path in zip(fields[::2], fields[1::2]):
        old_mode, new_mode, old, new, status = record.lstrip(b":").split(b" ")
        result[path] = (old_mode, new_mode, status), old.decode(), new.decode()
    return result


def lines(blob):
    """The blob's lines, split at newlines only (bytes.splitlines also splits at a carriage return)."""
    parts = git("cat-file", "blob", blob).split(b"\n")
    return [part + b"\n" for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def hunks(old, new):
    """Return the old file's lines and, per hunk, (index in the old file, removed, added)."""
    before, after = lines(old), lines(new)
    patch = git("diff", "--text", "--unified=0", "--inter-hunk-context=0", "--no-ext-diff",
                "--no-textconv", "--no-color", old, new)
    result = []
    # Without context every content line starts with -, + or a backslash, so this finds headers only.
    for header in (HUNK.match(line) for line in patch.split(b"\n") if line.startswith(b"@@ ")):
        start, removed, added_start, added = (int(value) if value else 1 for value in header.groups())
        index = start - 1 if removed else start  # an insertion follows line `start`
        added_index = added_start - 1 if added else added_start
        result.append((index, before[index:index + removed], after[added_index:added_index + added]))
    return before, result


def once(file_lines, block):
    size = len(block)
    return sum(file_lines[i:i + size] == block for i in range(len(file_lines) - size + 1)) == 1


def same_place(before, index, other_before, other_index, removed):
    if removed:
        return once(before, removed) and once(other_before, removed)
    for offset in (-1, 0):  # the line before the insertion, then the line after it
        here, there = index + offset, other_index + offset
        if 0 <= here < len(before) and 0 <= there < len(other_before) and before[here] == other_before[there]:
            if once(before, [before[here]]) and once(other_before, [before[here]]):
                return True
    return False


def edits(old, new):
    return [(removed, added) for _, removed, added in hunks(old, new)[1]]


def same_change(change, other):
    (shape, old, new), (other_shape, other_old, other_new) = change, other
    if shape != other_shape:
        return False
    if (old, new) == (other_old, other_new):
        return True
    old_mode, new_mode, status = shape
    if status != b"M" or not {old_mode, new_mode} <= REGULAR_FILES:
        return False
    before, ours = hunks(old, new)
    other_before, theirs = hunks(other_old, other_new)
    return bool(ours) and len(ours) == len(theirs) and all(
        (removed, added) == (other_removed, other_added)
        and same_place(before, index, other_before, other_index, removed)
        for (index, removed, added), (other_index, other_removed, other_added) in zip(ours, theirs)
    ) and edits(old, other_old) == edits(new, other_new)


def same_commit(parent, commit, other_parent, other_commit):
    if author(commit) != author(other_commit):
        return False
    ours, theirs = changes(parent, commit), changes(other_parent, other_commit)
    return bool(ours) and ours.keys() == theirs.keys() and all(
        same_change(ours[path], theirs[path]) for path in ours)


if __name__ == "__main__":
    try:
        sys.exit(0 if same_commit(*sys.argv[1:]) else 1)
    except (AttributeError, OSError, TypeError, ValueError, subprocess.CalledProcessError):
        sys.exit(1)
