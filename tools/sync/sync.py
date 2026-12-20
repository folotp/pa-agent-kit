#!/usr/bin/env python3
"""`./dev sync <rev> <target>`: copy the core at <rev> into a consumer repository, as one commit.

Run from the workshop (this repository). <rev> is a tag (`harness-vX.Y`) or any commit-ish; the core
is read from git at that revision, never from the working tree, so two runs of one tag give the same
bytes. <target> is the consumer's checkout.

What it writes in the target, on a new branch `harness-sync/<rev>`, in one commit:
  1. `.harness/`: replaced as a whole by the files named in `harness/core.files`, byte for byte.
     Nothing in it is ever merged or edited in place, so there is nothing to resolve.
     Every file is read from the resolved commit, not the revision name. `.harness/VERSION` records
     the revision and commit; `.harness/CHECKSUMS` lists mode, sha256 and path per file, which
     `./dev check` verifies. The checksum detects drift, not tampering: an agent could change both.
  2. Root files: the `dev` shim, the agent bindings of `harness/bindings/` and the `CLAUDE.md`
     stub. Written where the target has none, and replaced where the target's file is still byte
     for byte the previous core's template (committed under `.harness/`, issue #126): nothing of
     the consumer's is lost. Any other differing file leaves part of the core unwired, so sync
     refuses (exit 1, nothing written) unless `--keep-root <file>` or harness.toml keep_root names
     it; a kept file is reported with what stays unwired. A kept binding file that the synced
     `check-bindings` finds without the core guard entry gets that entry appended, the file's own
     entries untouched (issue #127); when that cannot make the check pass, the file keeps its bytes
     and the report gives the exact entry to add. A unique previous-template group is replaced
     in place. Ambiguous guard ownership refuses the sync before the branch is created.
  2b. Starting points (STARTERS), written only where the target has none and never compared after:
     `AGENTS.md` from `templates/AGENTS.md` (a heading and an empty marked block, filled in step 3)
     and `.github/dependabot.yml` from `templates/dependabot.yml`. An existing one is kept and
     reported. A `CLAUDE.md` whose first line is not `@AGENTS.md` is reported: Claude Code would
     not read the shared block.
  3. The shared block of `AGENTS.md` (between `harness:shared:begin` and `harness:shared:end`):
     replaced when both markers are present, otherwise reported.
  4. Link core skills into .agents/skills and any real .claude/skills directory.
     Report collisions, retire obsolete core links, and report a missing Claude directory link.
  5. Report missing CI and mise-bump workflows. The first local sync can seed mise-bump.yml
     from the selected core when it is absent. The report names PA's owner-token push.
     The bot PR path leaves workflows out of the sync commit.
  6. Migrate the legacy path keys of `.agents/hooks/agent-guard.json` (`protected.files`, `dirs`,
     `names_anywhere`, `dirs_anywhere`, `names_allowed`, read by repository guards before
     harness-v1.4) into the top-level `secret_paths` array of `harness.toml`, rule for rule, in the
     same commit as the core (review C4), inserted above the first table and the comment lines
     that introduce it (issue #128): the core guard reads only `secret_paths` and denies every
     call while a legacy key remains, so the move cannot be left for later. Refused, before anything
     is written, when `harness.toml` already declares `secret_paths` or the core parser rejects a rule.
Otherwise `harness.toml` and `mise.toml` belong to the consumer and are never touched.

With `--pr` the consumer runs offline verification before commit and full CI before push. A
blocked candidate keeps a per-worktree checkpoint for `--resume`. On success the branch is pushed and one PR is opened with `gh`, its body holding the report. The
caller supplies the credentials (an agent runs the whole command under harness/gh-token.sh); this
script never reads or prints a token. Without `--pr` nothing leaves the machine.

Refuses: a target that is not the top of a git work tree, is this repository, or has uncommitted
changes; an existing branch of the same name; a core file whose name contains whitespace.
Stdlib and git only, plus jq when a kept binding file is checked: the synced `check-bindings`
needs it, as the guard does; without it the report says the kept bindings could not be checked.
"""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WORKSHOP = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(WORKSHOP / "harness/lib"))
from github_policy import CLAUDE, CLAUDE_KEYS, CODEX, POLICY, claude_permissions, merge_claude

BEGIN, END = "<!-- harness:shared:begin -->", "<!-- harness:shared:end -->"
MISE_STARTER = ".github/workflows/mise-bump.yml"
MISE_ALTERNATE = ".github/workflows/mise-bump.yaml"
MISE_TEMPLATE = "templates/mise-bump.yml"
SKILLS_COMMAND = "mkdir -p .agents/skills .claude && ln -s ../.agents/skills .claude/skills"
GUARD_CONFIG = ".agents/hooks/agent-guard.json"
# The legacy path keys and the secret_paths rule for each item. harness/agent-guard parses each rule
# back into the list the legacy guard read: files (relative fnmatch), dirs (literal prefix),
# names_anywhere (last component fnmatch), dirs_anywhere (any component), names_allowed (exemption).
LEGACY_PATH_RULES = {"files": "{}", "dirs": "{}/", "names_anywhere": "**/{}",
                     "dirs_anywhere": "**/{}/", "names_allowed": "!**/{}"}


class SyncError(Exception):
    exit_code = 1


class PreflightBlocked(SyncError):
    """The detached checkout still contains the original files PA needs to inspect."""
    exit_code = 75


def git(cwd, *args, check=True, text=True, env=None):
    result = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=text, env=env)
    if check and result.returncode != 0:
        detail = result.stderr if text else result.stderr.decode(errors="replace")
        raise SyncError(f"git {' '.join(args[:2])} failed: {detail.strip()}")
    return result


def core_files(commit):
    """Return {path under harness/: (mode, bytes)} for the core at `commit`.

    `commit` is the resolved commit ID, never a revision name: a tag or branch that moves while
    sync runs could otherwise give files that disagree with VERSION (Codex C6).
    """
    manifest = git(WORKSHOP, "show", f"{commit}:harness/core.files").stdout
    wanted = [l.strip() for l in manifest.splitlines() if l.strip() and not l.startswith("#")]
    files = {}
    for entry in wanted:
        listing = git(WORKSHOP, "ls-tree", "-r", commit, "--", f"harness/{entry}").stdout.splitlines()
        if not listing:
            raise SyncError(f"core.files names {entry!r}, which does not exist at {commit[:12]}")
        for line in listing:
            meta, path = line.split("\t", 1)
            mode, kind, blob = meta.split()
            if kind != "blob" or mode == "120000":
                raise SyncError(f"{path}: only regular files can be core")
            name = path[len("harness/"):]
            if re.search(r"\s", name):
                raise SyncError(f"{path}: whitespace in a core file name")
            data = git(WORKSHOP, "cat-file", "blob", blob, text=False).stdout
            files[name] = (0o755 if mode == "100755" else 0o644, data)
    return files


def write(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


def replace_shared_block(current, template):
    """Return the new AGENTS.md text, or None when the markers are not both there exactly once."""
    if current.count(BEGIN) != 1 or current.count(END) != 1 or current.index(BEGIN) > current.index(END):
        return None
    head, rest = current.split(BEGIN, 1)
    tail = rest.split(END, 1)[1]
    return head + template.strip("\n") + tail


def root_files(files):
    """Return {root file of the consumer: the core file it is a copy of}."""
    roots = {"dev": "templates/dev", "CLAUDE.md": "templates/CLAUDE.md"}
    for name in files:
        if name.startswith(("bindings/", "reader-bindings/")):
            roots[name.split("/", 1)[1]] = name
    return roots


def unwired(dest):
    """What stays unwired while the root file `dest` is not the core's template (finding K22)."""
    clients = {".claude/settings.json": "Claude Code", ".codex/hooks.json": "Codex", ".agents/hooks.json": "Antigravity"}
    if dest == "dev":
        return "the core dispatcher (./dev check, gate, release verbs, git hooks of ./dev setup)"
    if dest in clients:
        return f"the core guard hook for {clients[dest]}"
    if dest == ".codex/rules/github-read.rules":
        return "the fixed GitHub read command rule"
    if dest == "CLAUDE.md":
        return "the CLAUDE.md stub that imports AGENTS.md"
    return "the core's copy of this file"


def check_destination(target, name, directory=False):
    """Reject redirected or unusable destinations before starting the consumer branch."""
    path = target / name
    for parent in path.relative_to(target).parents:
        ancestor = target / parent
        if ancestor.is_symlink() or (ancestor.exists() and not ancestor.is_dir()):
            raise SyncError(f"{name}: restore a repository directory at {parent}")
    if path.is_symlink() or (path.exists() and not (path.is_dir() if directory else path.is_file())):
        raise SyncError(f"{name}: restore a regular {'directory' if directory else 'file'} before syncing")


def differing_roots(target, files):
    different = []
    check_destination(target, ".harness", directory=True)
    for name, (_, aliases, _, _) in STARTERS.items():
        for path in (name, *aliases):
            check_destination(target, path)
    for dest, source in root_files(files).items():
        check_destination(target, dest)
        path = target / dest
        if not path.exists():
            continue
        mode, data = files[source]
        if bool(path.stat().st_mode & 0o111) != bool(mode & 0o111) or (mode == 0o755 and not os.access(path, os.X_OK)):
            raise SyncError(f"{dest}: restore template mode {mode:o} before syncing")
        if path.read_bytes() != data:
            different.append(dest)
    return sorted(different)


# Starting points, unlike root files: written only where the target has none of the given names,
# then the repository's own file, which it is expected to change (other ecosystems, its own rules),
# so an existing one is never compared with the template and never refused (24g D2, F1).
# {destination: (core template, other names that count as present, note when written, note when kept)}
STARTERS = {
    # Written before the shared block step below, which fills its empty marked block.
    "AGENTS.md": (
        "templates/AGENTS.md", (),
        "its shared block is filled below; write the section 'This repository'",
        "the repository's own; only its marked shared block is replaced",
    ),
    ".github/dependabot.yml": (
        "templates/dependabot.yml", (".github/dependabot.yaml",),
        "review its schedule and add the repository's other ecosystems below its entry",
        "the repository's own; `./dev check` judges its github-actions entry (cooldown, local actions)",
    ),
}


def write_when_absent(target, files):
    """Install missing starters supplied by the selected revision and report each one."""
    report = []
    for dest, (source, aliases, written, kept) in STARTERS.items():
        if source not in files:
            continue
        present = [name for name in (dest, *aliases) if (target / name).exists()]
        if present:
            report.append(f"- `{present[0]}` kept as it is ({kept})")
        else:
            mode, data = files[source]
            write(target / dest, data, mode)
            report.append(f"- `{dest}` written from `.harness/{source}` (was absent): {written}")
    return report


def recorded_roots(target):
    """Read standing exceptions through the core's harness.toml parser."""
    check_destination(target, "harness.toml")
    config = target / "harness.toml"
    if not config.exists():
        return []
    for kind, key, value in conf_records(config):
        if (kind, key) == ("conf", "keep_root"):
            return value.split()
    return []


def conf_records(config):
    """Parse a harness.toml with the core's parser: (kind, key, value) records, or SyncError."""
    result = subprocess.run(["awk", "-f", str(WORKSHOP / "harness/conf.awk"), str(config)],
                            capture_output=True, text=True)
    if result.returncode:
        raise SyncError(result.stderr.strip() or f"cannot read {config.name}")
    return [tuple(line.split("\t", 2)) for line in result.stdout.splitlines()]


def split_before_first_table(toml):
    """Split harness.toml where a new top-level key goes: before the first table (a top-level key
    must precede it) and before the comment lines directly above that table, which introduce it
    (issue #128). A comment separated from the table by a blank line is not moved."""
    lines = toml.splitlines(keepends=True)
    table = next((i for i, line in enumerate(lines) if line.startswith("[")), None)
    if table is None:
        return toml, ""
    while table > 0 and re.match(r"[ \t]*#", lines[table - 1]):
        table -= 1
    return "".join(lines[:table]), "".join(lines[table:])


def legacy_migration(target):
    """Plan the move of legacy guard path keys into harness.toml secret_paths (review C4).

    Returns None when the guard config holds no legacy key. Otherwise returns the new text of
    harness.toml and of the guard config, and the rules, after the core parser has accepted the
    new harness.toml and returned exactly those rules. Writes nothing.
    """
    check_destination(target, GUARD_CONFIG)
    path = target / GUARD_CONFIG
    if not path.exists():
        return None
    old_json = path.read_text(encoding="utf-8")
    try:
        conf = json.loads(old_json)
    except ValueError as error:
        raise SyncError(f"{GUARD_CONFIG} is not valid JSON: {error}")
    protected = conf.get("protected") if isinstance(conf, dict) else None
    legacy = [key for key in LEGACY_PATH_RULES if isinstance(protected, dict) and key in protected]
    if not legacy:
        return None
    rules = []
    for key in legacy:
        items = protected.pop(key)
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            raise SyncError(f"{GUARD_CONFIG}: protected.{key} is not a list of strings; move it to "
                            "harness.toml secret_paths by hand, then sync again")
        for item in items:
            name = item.removeprefix("./")
            if key in ("dirs", "dirs_anywhere"):
                name = name.rstrip("/")
            rule = LEGACY_PATH_RULES[key].format(name)
            if rule not in rules:
                rules.append(rule)
    if not protected:
        del conf["protected"]

    check_destination(target, "harness.toml")
    config = target / "harness.toml"
    old_toml = config.read_text(encoding="utf-8") if config.exists() else ""
    if re.search(r"(?m)^secret_paths[ \t]*=", old_toml):
        raise SyncError(f"harness.toml already declares secret_paths and {GUARD_CONFIG} still holds "
                        f"protected.{', protected.'.join(legacy)}: merge those rules into secret_paths "
                        "by hand and delete the keys, then sync again")
    head, tail = split_before_first_table(old_toml)
    if head and not head.endswith("\n"):
        head += "\n"
    line = "secret_paths = [" + ", ".join(f'"{rule}"' for rule in rules) + "]\n"
    new_toml = (head + f"# Paths no agent opens; moved from {GUARD_CONFIG} by the core sync.\n"
                + line + ("\n" + tail if tail else ""))
    probe = Path(tempfile.mkdtemp(prefix="harness-sync-conf.")) / "harness.toml"
    try:
        probe.write_text(new_toml, encoding="utf-8")
        try:
            records = conf_records(probe)
        except SyncError as error:
            raise SyncError(f"the legacy path rules of {GUARD_CONFIG} cannot become secret_paths "
                            f"({error}): move them to harness.toml by hand, then sync again")
    finally:
        shutil.rmtree(probe.parent, ignore_errors=True)
    parsed = [value for kind, key, value in records if (kind, key) == ("conf", "secret_paths")]
    if parsed != [" ".join(rules)]:
        raise SyncError(f"the core parser did not read back the migrated secret_paths of {GUARD_CONFIG}")
    return new_toml, json_like(conf, old_json), rules


def json_like(data, old_text):
    """Serialize `data` with the indentation of `old_text` (2 when none is found), keys in order."""
    indent = re.search(r'(?m)^( +)"', old_text)
    return json.dumps(data, indent=len(indent.group(1)) if indent else 2, ensure_ascii=False) + "\n"


def binding_findings(target, bindings):
    """Run the synced `.harness/check-bindings`, the one judge of whether a binding file calls the
    core guard. Returns ({binding file: its finding}, [lines naming no binding file]); its other
    finding, legacy guard keys, is left to `./dev check`."""
    result = subprocess.run([str(target / ".harness" / "check-bindings")], cwd=target,
                            capture_output=True, text=True)
    findings, other = {}, []
    # Findings are on stdout. stderr carries jq's own message for a file whose shape it cannot
    # walk, which still yields a finding; it counts only when no finding explains the exit.
    for line in result.stdout.splitlines():
        name = line.split(" ", 1)[0]
        if name in bindings:
            findings.setdefault(name, line)
        elif name != GUARD_CONFIG and line.strip():
            other.append(line)
    if result.returncode and not findings and not other:
        other.append(result.stderr.strip() or f"check-bindings exited {result.returncode}")
    return findings, other


ANTIGRAVITY_BINDING = ".agents/hooks.json"


def core_entries(dest, template):
    """The entries of a core binding template that a repository's file must hold: for
    Antigravity the template's top-level keys (a dict), otherwise its `hooks.PreToolUse` groups."""
    core = json.loads(template)
    return core if dest == ANTIGRAVITY_BINDING else core["hooks"]["PreToolUse"]


def merged_binding(dest, current, template):
    """Return `current` (bytes) with the core entries of `template` added, or None when its shape
    does not allow a merge. Append-only (issue #127): a Claude Code or Codex file gets the core
    group appended to `hooks.PreToolUse`, an Antigravity file gets the core's top-level key; none
    of the repository's own keys, groups or hooks is changed or removed, and an existing key of the
    core's name is left for the report."""
    try:
        conf = json.loads(current.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(conf, dict):
        return None
    entries = core_entries(dest, template)
    if dest == ANTIGRAVITY_BINDING:
        if any(key in conf for key in entries):
            return None
        conf.update(entries)
    else:
        hooks = conf.setdefault("hooks", {})
        groups = hooks.setdefault("PreToolUse", []) if isinstance(hooks, dict) else None
        if not isinstance(groups, list):
            return None
        groups.extend(entries)
    return json_like(conf, current.decode("utf-8")).encode()


def guard_commands(data):
    """Every hook `command` string in a binding file's JSON (bytes); empty when it does not parse."""
    try:
        stack, commands = [json.loads(data.decode("utf-8"))], set()
    except (UnicodeDecodeError, ValueError):
        return set()
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if isinstance(node.get("command"), str):
                commands.add(node["command"])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return commands


def binding_replacements(target, roots, files, kept):
    """Determine ownership from the committed baseline before switching branches."""
    replacements = {}
    for dest in sorted(kept):
        source = roots[dest]
        path = target / dest
        if not source.startswith("bindings/") or not path.is_file():
            continue
        previous = previous_template(target, source)
        incoming = files[source][1]
        try:
            current = json.loads(path.read_bytes())
        except (ValueError, UnicodeError):
            continue  # The existing missing-binding checker diagnoses malformed files.
        if not isinstance(current, dict):
            continue
        keyed = dest == ANTIGRAVITY_BINDING
        hooks = current.get("hooks", {})
        groups = current if keyed else hooks.get("PreToolUse") if isinstance(hooks, dict) else None
        if not isinstance(groups, dict if keyed else list):
            continue
        old = core_entries(dest, previous[1]) if previous else {}
        new = core_entries(dest, incoming)
        commands = guard_commands(incoming) | (guard_commands(previous[1]) if previous else set())
        candidates = []
        for key, group in (groups.items() if keyed else enumerate(groups)):
            group_commands = guard_commands(json.dumps(group).encode())
            if ((keyed and key in new) or commands & group_commands
                    or any(".harness/guard" in command for command in group_commands)):
                candidates.append(key)
        if not candidates:
            continue
        key = candidates[0]
        group = groups[key]
        if len(candidates) == 1:
            if keyed:
                if key in new and group == new[key]:
                    continue
                owned = key in old and group == old[key] and key in new
                counterpart = new.get(key)
            else:
                if group in new:
                    continue
                owned = len(old) == len(new) == 1 and group in old
                counterpart = new[0] if owned else None
            if owned:
                groups[key] = counterpart
                replacements[dest] = json_like(current, path.read_text()).encode()
                continue
        locations = ", ".join(str(i) if keyed else f"hooks.PreToolUse[{i}]" for i in candidates)
        raise SyncError(f"{dest}: ambiguous core guard ownership at {locations}; review these entries")
    return replacements


def merge_core_bindings(target, files, dests):
    """Give each kept binding file in `dests` the core guard entry it lacks (issue #127).

    check-bindings decides which files lack it; only those are rewritten, so a file that already
    calls the guard keeps its bytes. A merged file is checked again, and restored when it still
    fails (hooks disabled, a shape the merge cannot extend): then the report names the exact
    entries to add by hand. Returns the report lines."""
    findings, other = binding_findings(target, dests)
    if other:
        return [f"- The kept bindings ({', '.join(f'`{d}`' for d in dests)}) could not be checked "
                f"(`.harness/check-bindings`: {'; '.join(other)}): run `./dev check` and merge what it names"]
    originals = {}
    for dest in sorted(findings):
        path = target / dest
        original = path.read_bytes()
        merged = merged_binding(dest, original, files[f"bindings/{dest}"][1])
        if merged is not None:
            path.write_bytes(merged)
            originals[dest] = original
    remaining = binding_findings(target, dests)[0] if originals else findings
    report = []
    for dest in sorted(findings):
        if dest not in remaining:
            report.append(f"- `{dest}`: the core guard entry of `.harness/bindings/{dest}` was added to it; "
                          "the repository's own entries are unchanged")
            continue
        if dest in originals:
            (target / dest).write_bytes(originals[dest])
        entries = json.dumps(core_entries(dest, files[f"bindings/{dest}"][1]), ensure_ascii=False)
        where = "top-level object these keys" if dest == ANTIGRAVITY_BINDING else "`hooks.PreToolUse` list these groups"
        report.append(f"- `{dest}` does NOT call the core guard and the sync could not add it "
                      f"(check-bindings: {remaining[dest]}). Add to its {where}: `{entries}`")
    return report


def previous_template(target, source):
    """Return (mode, bytes) of `.harness/<source>` as committed at the target's HEAD, the core it
    was last synced to, or None when that core did not have it (or there was none)."""
    path = f".harness/{source}"
    entry = git(target, "ls-tree", "HEAD", "--", path).stdout
    if not entry:
        return None
    mode, kind, oid = entry.split("\t", 1)[0].split()
    if kind != "blob":
        raise SyncError(f"{path}: expected a tracked core template")
    return int(mode, 8) & 0o777, git(target, "cat-file", "blob", oid, text=False).stdout


def equals_previous_template(target, dest, source):
    """Whether the root file `dest` is still byte for byte the previous core's template (issue
    #126): then it holds nothing of the repository's, and the sync may replace it."""
    previous = previous_template(target, source)
    return previous is not None and (target / dest).read_bytes() == previous[1]


def template_change(target, source, template):
    """Compare the template committed with the consumer's previous core, including its mode."""
    previous = previous_template(target, source)
    if previous is None:
        return "no previous core template"
    return "core template unchanged" if previous == template else "core template changed"


def kept_policy_settings(target, files, kept):
    """Plan changes to the owned keys of a kept Claude binding before sync writes anything."""
    if POLICY not in files:
        return {}
    claude = CLAUDE.as_posix()
    codex = CODEX.as_posix()
    if codex in kept and (target / codex).exists() and (target / codex).read_bytes() != files[f"bindings/{codex}"][1]:
        raise SyncError(f"{codex} is generated by the core: move repository rules to another .rules file, "
                        "then sync without keeping the generated file")
    if claude not in kept or not (target / claude).exists():
        return {}
    source = f"bindings/{claude}"
    previous = previous_template(target, source)
    try:
        current = claude_permissions(json.loads((target / claude).read_bytes()))
    except ValueError:
        # The retained-binding report already names how to repair an unusable settings file.
        return {}
    try:
        expected = claude_permissions(json.loads(files[source][1]))
        old = claude_permissions(json.loads(previous[1])) if previous else {}
        rules = {key: expected[key] for key in CLAUDE_KEYS}
    except (ValueError, KeyError) as exc:
        raise SyncError(f"{claude}: cannot merge generated GitHub permissions ({exc})") from exc
    for key, rule in rules.items():
        if current.get(key) in (old.get(key), rule):
            continue
        if key not in old:
            raise SyncError(f"{claude}: permissions.{key} holds repository rules, and the core's GitHub policy "
                            "now owns that key. Propose the rules for the core policy or remove them, then sync again.")
        raise SyncError(f"{claude}: permissions.{key} differs from the previous core. "
                        "Review the local rules before adopting the generated GitHub policy.")
    return rules


def install(target, rev, commit, files, kept=(), changes=None, seed_mise=False, migration=None, updated=()):
    """Write the target tree. Returns the report lines. `kept` are differing root files that
    the caller or repository named; `updated` are differing root files that still equal the
    previous core's template, replaced by the new one; main() refused any other differing root
    file before. `migration` is the plan of legacy_migration(), validated before anything was
    written."""
    if changes is None:
        changes = {dest: template_change(target, source, files[source])
                   for dest, source in root_files(files).items() if dest in kept}
    report = []
    harness = target / ".harness"
    if harness.exists():
        shutil.rmtree(harness)
    for name, (mode, data) in files.items():
        write(harness / name, data, mode)
    write(harness / "VERSION", f"core {rev}\ncommit {commit}\n".encode(), 0o644)
    # One line per file: mode, sha256, path (`./dev check` verifies all three; Codex C6).
    modes = {name: mode for name, (mode, _) in files.items()}
    sums = sorted(
        (p, modes.get(p, 0o644), hashlib.sha256((harness / p).read_bytes()).hexdigest())
        for p in [*files, "VERSION"]
    )
    write(harness / "CHECKSUMS", "".join(f"{m:o} {h} {p}\n" for p, m, h in sums).encode(), 0o644)
    report.append(f"- `.harness/` replaced: {len(files)} core files, VERSION, CHECKSUMS (with modes)")

    for dest, source in sorted(root_files(files).items()):
        mode, data = files[source]
        path = target / dest
        if not path.exists():
            write(path, data, mode)
            report.append(f"- `{dest}` installed (was absent)")
        elif dest in updated:
            write(path, data, mode)
            report.append(f"- `{dest}` updated to the core template (it was the previous core's template, unchanged)")
        elif path.read_bytes() != data:
            if dest not in kept:
                raise SyncError(f"{dest} differs from the core template and was not named with --keep-root")
            report.append(
                f"- `{dest}` DIFFERS from the core template; kept by request. Verify {unwired(dest)} "
                f"in the retained file (compare with `.harness/{source}`): {changes[dest]}")

    report.extend(write_when_absent(target, files))
    if MISE_TEMPLATE in files and not any(
        (target / path).exists() for path in (MISE_STARTER, MISE_ALTERNATE)
    ):
        if seed_mise:
            mode, data = files[MISE_TEMPLATE]
            write(target / MISE_STARTER, data, mode)
            report.append(f"- `{MISE_STARTER}` written from `.harness/{MISE_TEMPLATE}`. "
                          "PA pushes this branch with `/dev-run-with-owner-token`.")
        else:
            report.append(f"- `{MISE_STARTER}` is absent. Copy `.harness/{MISE_TEMPLATE}` "
                          "when adopting the bump workflow. PA pushes that commit with `/dev-run-with-owner-token`.")

    agents = target / "AGENTS.md"
    template = files["templates/AGENTS.shared.md"][1].decode()
    if not agents.exists():
        report.append("- `AGENTS.md` is absent: the shared block was not installed")
    else:
        old = agents.read_text(encoding="utf-8")
        new = replace_shared_block(old, template)
        if new is None:
            report.append("- `AGENTS.md` has no single marked shared block: not touched")
        elif new != old:
            agents.write_text(new, encoding="utf-8")
            report.append("- `AGENTS.md`: shared block replaced")
        else:
            report.append("- `AGENTS.md`: shared block already current")
    claude = target / "CLAUDE.md"
    if claude.exists() and claude.read_text(encoding="utf-8").split("\n", 1)[0].strip() != "@AGENTS.md":
        report.append("- `CLAUDE.md` does not start with `@AGENTS.md`: Claude Code does not read `AGENTS.md` (and its "
                      "shared block) while `CLAUDE.md` exists; make `@AGENTS.md` its first line (as `.harness/templates/CLAUDE.md`)")

    if "skill-links" in files:
        links = subprocess.run([str(harness / "skill-links"), "--install"], cwd=target,
                               capture_output=True, text=True)
        if links.returncode:
            raise SyncError(f"skill link installation failed: {links.stderr.strip()}")
        report.extend(f"- {line}" for line in links.stdout.splitlines())

    link = target / ".claude" / "skills"
    if not link.exists() and not link.is_symlink():
        report.append(f"- `.claude/skills` is not the symlink to `../.agents/skills`; not changed. To create it: `{SKILLS_COMMAND}`")

    if migration:
        new_toml, new_json, rules = migration
        (target / "harness.toml").write_text(new_toml, encoding="utf-8")
        (target / GUARD_CONFIG).write_text(new_json, encoding="utf-8")
        report.append(f"- `{GUARD_CONFIG}`: its legacy path keys moved to `harness.toml` `secret_paths` "
                      f"({len(rules)} rules: {', '.join(f'`{rule}`' for rule in rules)}). Compare them with "
                      "the removed keys before merging; the core guard reads only `secret_paths`.")

    # After the migration, so that check-bindings judges the bindings only.
    kept_bindings = sorted(dest for dest, source in root_files(files).items()
                           if source.startswith("bindings/") and dest in kept and (target / dest).is_file())
    if kept_bindings and "check-bindings" in files:
        report.extend(merge_core_bindings(target, files, kept_bindings))

    report.extend(install_kept_reader_entries(target, files, kept))
    if "templates/ci.yml" in files and not runs_dev_ci(target):
        report.append(
            "- No workflow under `.github/workflows/` runs `./dev ci`: copy `.harness/templates/ci.yml` to "
            "`.github/workflows/ci.yml`; PA pushes that commit with the owner token (`/dev-run-with-owner-token`: "
            "a bot cannot push a workflow file), then makes `Core checks` a required check")
    return report


def install_kept_reader_entries(target, files, kept):
    """Add the narrow Claude permission to a retained, working guard binding."""
    dest = ".claude/settings.json"
    path = target / dest
    source = f"bindings/{dest}"
    if dest not in kept or source not in files or not path.is_file():
        return []
    findings, other = binding_findings(target, [dest])
    if findings or other:
        return []
    original = path.read_text(encoding="utf-8")
    current = json.loads(original)
    expected = json.loads(files[source][1])
    changed = False
    for group, key in (("permissions", "allow"), ("sandbox", "excludedCommands")):
        if key not in expected.get(group, {}):
            continue
        settings = current.setdefault(group, {})
        values = settings.setdefault(key, []) if isinstance(settings, dict) else None
        if isinstance(values, list):
            missing = [entry for entry in expected[group][key] if entry not in values]
            values.extend(missing)
            changed = changed or bool(missing)
    if not changed:
        return []
    path.write_text(json_like(current, original), encoding="utf-8")
    return [f"- `{dest}`: added the fixed GitHub reader permission; existing settings retained"]



def runs_dev_ci(target):
    """Whether a workflow of the target runs `./dev ci` (24g W6: the CI template is reported,
    never written, because a workflow file in the sync commit would make the bot's push fail)."""
    workflows = target / ".github" / "workflows"
    if not workflows.is_dir():
        return False
    # Recognize a standalone command at jobs.*.steps[*].run. Uncertain cases keep the advisory.
    probe = WORKSHOP / "harness" / "check-pins.rb"
    return subprocess.run([str(probe), "--ci-step"], cwd=target, check=False).returncode == 0


def verification_env():
    """Consumer verification runs without the publishing token or workshop mise context."""
    env = os.environ.copy()
    for name in ("GH_TOKEN", "GITHUB_TOKEN", "DEV_UNDER_MISE"):
        env.pop(name, None)
    return env


def consumer_check(target, verb):
    result = subprocess.run(["./dev", verb], cwd=target, env=verification_env())
    if result.returncode:
        raise SyncError(f"consumer ./dev {verb} exited {result.returncode}; publication pending")


def worktree_file(target, name):
    """Git resolves private metadata for this checkout, including linked worktrees."""
    return Path(git(target, "rev-parse", "--path-format=absolute", "--git-path", name).stdout.strip())


def checkpoint(target, value):
    """Save the expected candidate before running external commands that may change it."""
    path = worktree_file(target, "harness-sync-candidate")
    path.write_text(value + "\n")
    return path


def commit_checked(target, rev, message):
    tree = git(target, "write-tree").stdout
    head = git(target, "rev-parse", "HEAD").stdout.strip()
    checkpoint(target, f"{head}.{tree.strip()}")
    consumer_check(target, "check")
    if (git(target, "diff", "--quiet", check=False).returncode
            or git(target, "ls-files", "--others", "--exclude-standard").stdout
            or tree != git(target, "write-tree").stdout):
        raise SyncError("consumer check changed the candidate; review the worktree")
    git(target, "commit", "-q", "-m", f"chore: sync harness core {rev}", "-m", message.read_text(), env=verification_env())
    message.unlink()


def publish(target, branch, rev, body):
    head = git(target, "rev-parse", "HEAD").stdout.strip()
    record = checkpoint(target, head)
    consumer_check(target, "ci")
    if git(target, "status", "--porcelain").stdout.strip() or git(target, "rev-parse", "HEAD").stdout.strip() != head:
        raise SyncError("consumer CI changed the candidate; review the worktree before publishing")
    remote = git(target, "ls-remote", "--heads", "origin", f"refs/heads/{branch}").stdout.split()
    if remote and remote[0] != head:
        raise SyncError(f"remote {branch} differs from verified HEAD; review before publishing")
    if not remote:
        git(target, "push", "origin", f"HEAD:refs/heads/{branch}",
            env={**os.environ, "HARNESS_SYNC_PUSH": "1"})
    else:
        existing = subprocess.run(["gh", "pr", "list", "--state", "all", "--head", branch,
                                   "--json", "url,headRefOid,state,isCrossRepository"], cwd=target,
                                  capture_output=True, text=True)
        if existing.returncode:
            raise SyncError(f"could not inspect existing PR: {existing.stderr.strip()}")
        for pr in json.loads(existing.stdout):
            if not pr["isCrossRepository"] and pr["headRefOid"] == head:
                if pr["state"] == "CLOSED":
                    raise SyncError("the candidate PR was closed; review before continuing")
                record.unlink()
                print(pr["url"])
                return
    title = f"chore: sync harness core {rev}"
    pr = subprocess.run(
        ["gh", "pr", "create", "--head", branch, "--title", title, "--body", body],
        cwd=target, capture_output=True, text=True,
    )
    if pr.returncode != 0:
        raise SyncError(f"gh pr create failed: {pr.stderr.strip()}")
    record.unlink()
    print(pr.stdout.strip())


def main(argv):
    parser = argparse.ArgumentParser(prog="./dev sync", description=__doc__.split("\n")[0])
    parser.add_argument("rev", help="core tag (harness-vX.Y) or commit-ish of this repository")
    parser.add_argument("target", help="checkout of the consumer repository")
    parser.add_argument("--pr", action="store_true", help="push the branch and open the PR with gh")
    parser.add_argument("--keep-root", action="append", default=[], metavar="FILE",
                        help="keep this differing root file (dev, CLAUDE.md, a binding) as it is; repeatable")
    parser.add_argument("--resume", metavar="HEAD", help="publish a verified existing candidate")
    if argv == ["--publication-protocol"]:
        print("consumer-ci-v1")
        return 0
    args = parser.parse_args(argv)

    target = Path(args.target).resolve()
    top = git(target, "rev-parse", "--show-toplevel", check=False)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != target:
        raise SyncError(f"{target} is not the top of a git work tree")
    if target == WORKSHOP:
        raise SyncError("the target is the workshop itself")
    if not args.resume and git(target, "status", "--porcelain").stdout.strip():
        raise SyncError("the target has uncommitted changes; sync starts from a clean tree")
    commit = git(WORKSHOP, "rev-parse", "--verify", f"{args.rev}^{{commit}}").stdout.strip()
    branch = "harness-sync/" + re.sub(r"[^A-Za-z0-9._-]", "-", args.rev)
    message = worktree_file(target, "harness-sync-message")
    if args.resume:
        record = worktree_file(target, "harness-sync-candidate")
        if not record.is_file() or record.read_text().strip() != args.resume:
            raise SyncError("resume checkpoint differs; inspect the candidate before proceeding")
        head, _, tree = args.resume.partition(".")
        if (not args.pr or git(target, "branch", "--show-current").stdout.strip() != branch
                or git(target, "rev-parse", "HEAD").stdout.strip() != head
                or (target / ".harness/VERSION").read_text().splitlines() != [f"core {args.rev}", f"commit {commit}"]):
            raise SyncError("resume requires the original clean sync branch, candidate HEAD and core revision")
        if tree:
            if git(target, "diff", "--quiet", check=False).returncode or git(target, "ls-files", "--others", "--exclude-standard").stdout:
                raise SyncError("unstaged changes in sync candidate; review the worktree")
            if not message.is_file() or git(target, "write-tree").stdout.strip() != tree:
                raise SyncError("staged candidate changed; review the worktree")
            commit_checked(target, args.rev, message)
        if git(target, "status", "--porcelain").stdout.strip():
            raise SyncError("resume requires a clean candidate")
        publish(target, branch, args.rev, git(target, "log", "-1", "--format=%b").stdout)
        return 0
    if git(target, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0:
        raise SyncError(f"branch {branch} already exists in the target")

    files = core_files(commit)
    roots = root_files(files)
    kept = set(args.keep_root) | set(recorded_roots(target))
    unknown = sorted(kept - set(roots))
    if unknown:
        raise SyncError(f"harness.toml keep_root or --keep-root names no root file of the core: {', '.join(unknown)} (root files: {', '.join(sorted(roots))})")
    differing = differing_roots(target, files)
    # Still the previous core's template: nothing of the repository's is lost by replacing it
    # (issue #126). A file named to keep stays kept: that choice is explicit.
    unchanged = {dest for dest in differing if equals_previous_template(target, dest, roots[dest])}
    updated = sorted(unchanged - kept)
    # Any other differing root file leaves part of the core unwired (finding K22): refused unless named.
    changes = {dest: template_change(target, roots[dest], files[roots[dest]])
               + ("; the file is the previous core template, so the sync would update it if not kept"
                  if dest in unchanged else "")
               for dest in differing if dest not in updated}
    refused = [dest for dest in changes if dest not in kept]
    if refused:
        lines = "\n".join(
            f"  {dest}: already selected to keep ({status})" if dest in kept
            else f"  {dest}: verify {unwired(dest)} before keeping this file ({status})"
            for dest, status in changes.items())
        raise SyncError(
            f"root files differ from the core templates at {args.rev}:\n{lines}\n"
            "Make each one the template (delete it and sync again, or merge the template into it), "
            "or keep it on purpose with --keep-root <file> or a harness.toml keep_root array.")
    replacements = binding_replacements(target, roots, files, kept)
    policy_settings = kept_policy_settings(target, files, kept)
    migration = legacy_migration(target)
    seed_mise = MISE_TEMPLATE in files and not args.pr and not (target / ".harness/VERSION").exists()
    if seed_mise:
        check_destination(target, MISE_STARTER)
        check_destination(target, MISE_ALTERNATE)
    if args.pr:
        probe = WORKSHOP / "harness/lib/preflight.sh"
        result = subprocess.run(["/bin/bash", str(probe), branch], cwd=target,
                                env=verification_env())
        if result.returncode:
            raise PreflightBlocked("consumer preflight blocked before migration; offline verification: ./dev check; "
                            "candidate checks, push and PR pending")
    git(target, "switch", "-c", branch)
    try:
        for dest, data in replacements.items():
            (target / dest).write_bytes(data)
        report = install(target, args.rev, commit, files, kept=kept, changes=changes, seed_mise=seed_mise,
                         migration=migration, updated=updated)
        if policy_settings and not any(binding_findings(target, [CLAUDE.as_posix()])):
            path = target / CLAUDE
            original = path.read_text(encoding="utf-8")
            settings = json.loads(original)
            merged = merge_claude(settings, policy_settings)
            if settings != merged:
                path.write_text(json_like(merged, original), encoding="utf-8")
                report.append(f"- `{CLAUDE}`: refreshed the core's GitHub approval rules; other settings retained")
        report.extend(f"- Replaced the previous core guard in place in `{dest}`." for dest in replacements)
        git(target, "add", "-A")
        if not git(target, "status", "--porcelain").stdout.strip():
            raise SyncError("nothing changed: the target already has this core")
        body = f"Sync the harness core at `{args.rev}` ({commit[:12]}).\n\n" + "\n".join(report) + "\n"
    except SyncError:
        # A partial install can contain work the operator needs to inspect.
        if not git(target, "status", "--porcelain").stdout.strip():
            git(target, "switch", "-", check=False)
            git(target, "branch", "-d", branch, check=False)
        raise
    print(body)
    if args.pr:
        message.write_text(body)
        try:
            commit_checked(target, args.rev, message)
            publish(target, branch, args.rev, body)
        except SyncError:
            record = worktree_file(target, "harness-sync-candidate")
            if record.exists() and os.environ.get("HARNESS_SYNC_LAUNCHER") != "1":
                wrapper = target / ".harness/gh-token.sh"
                command = [str(wrapper), os.environ.get("HARNESS_BOT", "codex"), "--",
                           "/usr/bin/python3", "-IB", str(Path(__file__).resolve()),
                           args.rev, str(target), "--pr", "--resume", record.read_text().strip()]
                print(f"Terminal: cd {shlex.quote(str(target))} && {shlex.join(command)}", file=sys.stderr)
            raise
    else:
        git(target, "commit", "-q", "-m", f"chore: sync harness core {args.rev}", "-m", body)
    print(git(target, "show", "--stat", "--format=", "HEAD").stdout)
    if args.pr:
        return 0
    if git(target, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD", "--", MISE_STARTER).stdout.strip():
        print(f"Branch {branch} committed in {target}. Review the workflow and use /dev-run-with-owner-token for the push.")
    else:
        print(f"Branch {branch} committed in {target}. Review the commit, then push it and open the PR.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SyncError as error:
        print(f"sync: {error}", file=sys.stderr)
        sys.exit(error.exit_code)
