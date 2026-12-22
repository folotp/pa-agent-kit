"""Render the core's GitHub approval policy into committed client bindings.

Run from the workshop with --write after editing the policy. The workshop's
bindings and its active client files are both generated. A consumer receives
them through core sync. --check is read-only in either layout.
"""

import argparse
import json
import re
import sys
from pathlib import Path


POLICY = "github-policy.json"
CLAUDE = Path(".claude/settings.json")
CODEX = Path(".codex/rules/github.rules")
CLAUDE_KEYS = ("ask", "deny")
DECISIONS = {"allow", "ask", "pa", "deny"}
# Rendered decision per client: (Claude Code permissions key, Codex prefix_rule decision).
# `pa` renders as a deny: only PA's identity may act, so the agent never runs it.
RENDERED = {"ask": ("ask", "prompt"), "pa": ("deny", "forbidden"), "deny": ("deny", "forbidden")}
ROW_KEYS = {"id", "operation", "decision", "prefixes", "claude", "guard", "contextual", "enforced_by"}
# Agents run GitHub writes through the core's bot wrapper (`<core>/gh-token.sh <bot> [--repo R] -- CMD`)
# until the plain agent login replaces it. Each rule is therefore rendered a second time behind the
# wrapper, for the bots only: the owner mode is PA's own attended procedure.
WRAPPER_PATHS = ["harness/gh-token.sh", "./harness/gh-token.sh", ".harness/gh-token.sh", "./.harness/gh-token.sh"]
WRAPPER_BOTS = ["claude", "codex", "antigravity"]
# A literal argument is written into a Claude rule as is, so it must be a plain shell word.
PLAIN_WORD = re.compile(r"[^\s'\"\\`$;&|<>()*]+")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip()) and "\n" not in value and "\r" not in value


def policy_rows(path):
    """Validate policy input before rendering any client file."""
    policy = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(policy, dict) or set(policy) != {"version", "operations"}
            or type(policy["version"]) is not int or policy["version"] != 1
            or not isinstance(policy["operations"], list) or not policy["operations"]):
        raise ValueError(f"{path.name}: expected version 1 and a nonempty operations list")
    ids = set()
    for index, row in enumerate(policy["operations"], 1):
        if not isinstance(row, dict):
            raise ValueError(f"{path.name}: operation {index} must be an object")
        key = row.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z_]*", key) or key in ids:
            raise ValueError(f"{path.name}: operation {index} needs a unique lowercase id")
        ids.add(key)
        decision = row.get("decision")
        if (set(row) - ROW_KEYS or not nonempty(row.get("operation"))
                or not isinstance(decision, str) or decision not in DECISIONS):
            raise ValueError(f"{path.name}: {key} needs a description and a supported decision")
        if "enforced_by" in row and (decision != "deny" or not nonempty(row["enforced_by"])):
            raise ValueError(f"{path.name}: {key} can use enforced_by only for a GitHub deny")
        prefixes = row.get("prefixes", [])
        if not isinstance(prefixes, list) or any(
                not isinstance(prefix, list) or not prefix
                or not all(isinstance(arg, str) and PLAIN_WORD.fullmatch(arg) for arg in prefix)
                for prefix in prefixes):
            raise ValueError(f"{path.name}: {key} prefixes must be lists of plain literal arguments")
        for name in ("claude", "guard", "contextual"):
            values = row.get(name, [])
            if not isinstance(values, list) or not all(map(nonempty, values)):
                raise ValueError(f"{path.name}: {key} {name} must be a list of strings")
        if any(not re.fullmatch(r"Bash\(.+\)", rule) for name in ("claude", "guard") for rule in row.get(name, [])):
            raise ValueError(f"{path.name}: {key} Claude and guard rules must be Bash rules")
        if "guard" in row and decision == "allow":
            raise ValueError(f"{path.name}: {key} allows its forms, so the guard has nothing to decide")
        if not any(row.get(name) for name in ("prefixes", "claude", "guard", "contextual")):
            raise ValueError(f"{path.name}: {key} is missing command forms")
    return policy["operations"]


def client_rules(rows):
    """Leave normal client approvals in place for allow; GitHub handles its own denies.

    Only `prefixes` and `claude` render. `guard` lists forms the guard decides by their target,
    which a rendered rule would decide the same way for every target. `contextual` documents
    forms no client rule can express; the guard or GitHub keeps carrying them. Every rule is also
    rendered behind the bot wrapper (WRAPPER_PATHS, WRAPPER_BOTS).
    """
    claude = {key: [] for key in CLAUDE_KEYS}
    codex = ["# Generated from the core's github-policy.json. Edit the policy and regenerate."]
    codex_decisions = {}
    for row in rows:
        if row["decision"] == "allow" or "enforced_by" in row:
            continue
        claude_key, codex_decision = RENDERED[row["decision"]]
        prefixes = row.get("prefixes", [])
        commands = [f"{' '.join(prefix)} *" for prefix in prefixes]
        commands += [rule[len("Bash("):-1] for rule in row.get("claude", [])]
        for command in commands:
            claude[claude_key].append(f"Bash({command})")
            claude[claude_key].extend(f"Bash(*gh-token.sh {bot}*-- {command})" for bot in WRAPPER_BOTS)
        justification = json.dumps(row["operation"], ensure_ascii=False)
        for prefix in prefixes:
            tokens = tuple(prefix)
            previous = codex_decisions.get(tokens)
            if previous is not None:
                if previous != codex_decision:
                    raise ValueError(f"{POLICY}: conflicting decisions for {' '.join(prefix)}")
                continue
            codex_decisions[tokens] = codex_decision
            for pattern in (prefix, [WRAPPER_PATHS, WRAPPER_BOTS, "--", *prefix]):
                codex.append(f"prefix_rule(pattern = {json.dumps(pattern)}, "
                             f"decision = {json.dumps(codex_decision)}, justification = {justification})")
    for key in claude:
        claude[key] = list(dict.fromkeys(claude[key]))
    if set(claude["ask"]) & set(claude["deny"]):
        raise ValueError(f"{POLICY}: the same Claude Bash rule cannot be both ask and deny")
    return claude, "\n".join(codex) + "\n"


def claude_permissions(settings):
    if not isinstance(settings, dict) or not isinstance(settings.get("permissions", {}), dict):
        raise ValueError("settings and permissions must be JSON objects")
    return settings.get("permissions", {})


def merge_claude(settings, rules):
    """Own permissions.ask and permissions.deny. Preserve the other settings."""
    return {**settings, "permissions": {**claude_permissions(settings), **rules}}


def safe_path(root, relative):
    """Read or write ordinary repository files only, without following binding symlinks."""
    for parent in relative.parents:
        path = root / parent
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f"{parent}: expected a repository directory")
    path = root / relative
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"{relative}: expected a regular file")
    return path


def changes_to_bindings(core, claude, codex):
    """Build every change before writing. Compare only owned keys in Claude JSON."""
    root = core.parent
    relative_core = core.relative_to(root)
    changes = {}
    for base in (relative_core / "bindings", Path(".")):
        claude_path = safe_path(root, base / CLAUDE)
        try:
            settings = json.loads(claude_path.read_text(encoding="utf-8")) if claude_path.exists() else {}
            permissions = claude_permissions(settings)
        except ValueError as exc:
            raise ValueError(f"{base / CLAUDE}: {exc}") from exc
        if any(permissions.get(key) != claude[key] for key in CLAUDE_KEYS):
            changes[claude_path] = json.dumps(merge_claude(settings, claude), ensure_ascii=False, indent=2) + "\n"
        codex_path = safe_path(root, base / CODEX)
        if not codex_path.exists() or codex_path.read_bytes() != codex.encode("utf-8"):
            changes[codex_path] = codex
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="fail on generated client binding drift")
    mode.add_argument("--write", action="store_true", help="regenerate client bindings in the workshop")
    args = parser.parse_args()
    core = Path(__file__).resolve().parents[1]
    try:
        if args.write and core.name != "harness":
            raise ValueError("regenerate in the workshop and sync the core to this consumer")
        rows = policy_rows(safe_path(core, Path(POLICY)))
        changes = changes_to_bindings(core, *client_rules(rows))
        fix = ("regenerate with PA's approval: python3 -B harness/lib/github_policy.py --write"
               if core.name == "harness" else "restore the generated settings from the synced core")
        for path, content in changes.items():
            relative = path.relative_to(core.parent)
            if args.check:
                print(f"{relative}: GitHub policy drift; {fix}", file=sys.stderr)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                print(f"rendered {relative}")
        return int(args.check and bool(changes))
    except (ValueError, OSError) as exc:
        print(f"github-policy: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
