"""Render the core's GitHub approval policy and agent identity into committed client bindings.

Run from the workshop with --write after editing the policy. The workshop's
bindings and its active client files are both generated. A consumer receives
them through core sync. --check is read-only in either layout. The Codex settings
file is the repository's own, so its identity is checked, never written.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


POLICY = "github-policy.json"
CLAUDE = Path(".claude/settings.json")
CODEX = Path(".codex/rules/github.rules")
CODEX_CONFIG = Path(".codex/config.toml")
CODEX_TEMPLATE = Path("templates/codex-config.toml")
IDENTITY = "agent-identity"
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


def identity_env(path):
    """The four git variables that make the agent account author and committer of each commit."""
    fields = {}
    for field in ("name", "email"):
        read = subprocess.run(["git", "config", "-f", str(path), f"user.{field}"], capture_output=True, text=True)
        fields[field] = read.stdout.rstrip("\n")
        # A quote, a backslash or an angle bracket would break the TOML line or git's own ident format.
        if read.returncode or not re.fullmatch(r"[^\s\"\\<>]+", fields[field]):
            raise ValueError(f"{path.name}: expected a plain user.name and user.email")
    return {f"GIT_{role}_{field.upper()}": fields[field] for role in ("AUTHOR", "COMMITTER") for field in ("name", "email")}


def codex_identity_gaps(text, identity):
    """The identity lines that a Codex config.toml lacks. Python 3.9 has no TOML reader, so each line is
    looked for as the template writes it, inside the one table that Codex reads it from."""
    table = re.search(r"(?ms)^\[shell_environment_policy\.set\][ \t]*(?:#[^\n]*)?\n(.*?)(?=^[ \t]*\[|\Z)", text)
    present = [line.strip() for line in table[1].splitlines()] if table else []
    return [line for line in (f'{name} = "{value}"' for name, value in identity.items()) if line not in present]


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


def claude_env(settings):
    env = settings.get("env", {})
    if not isinstance(env, dict):
        raise ValueError("env must be a JSON object")
    return env


def permission_rules(permissions, key):
    """The rules of one permissions list. Any other value is refused: Claude Code may reject the
    whole file for it, and with the file every rendered refusal."""
    rules = permissions.get(key)
    if rules is None:
        return []
    if not isinstance(rules, list) or not all(isinstance(rule, str) for rule in rules):
        raise ValueError(f"permissions.{key} must be a list of rule strings")
    return rules


def merge_entries(current, previous, generated):
    """Own only the generated entries of a list that also holds the repository's (issue #342).

    `previous` is the last rendering. Its entries that are no longer generated leave, missing
    generated ones are appended, and every other entry keeps its place. An entry equal to a
    rendered one counts as rendered. `tools/sync/sync.py` merges a kept file the same way, without
    importing this module; a test compares the two.
    """
    retired = [entry for entry in previous if entry not in generated]
    kept = [entry for entry in current if entry not in retired]
    return kept + [entry for entry in generated if entry not in kept]


def refuse_negated_rules(current, generated):
    """Refuse the one repository entry that could widen a rendered rule.

    Claude Code decides deny, then ask, then allow, whatever the rules' order or specificity, so a
    repository `ask` or `allow` beside a rendered `deny` never opens it, and a repository `deny` only
    narrows. A negated pattern (`Tool(!...)`) is the exception: it carves calls out of the rules
    listed before it. It is documented for path rules only, so for a tool that the policy renders
    rules for it is refused rather than trusted to do nothing.
    """
    tools = {rule.split("(", 1)[0] for key in CLAUDE_KEYS for rule in generated[key]}
    for key in CLAUDE_KEYS:
        for rule in current[key]:
            tool, _, pattern = rule.partition("(")
            if tool.strip() in tools and pattern.lstrip().startswith("!"):
                raise ValueError(f"permissions.{key}: {rule} negates a pattern and could void a rule of {POLICY}")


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


def read_claude(root, relative):
    """One Claude settings file: (path, settings, {key: its rules})."""
    path = safe_path(root, relative)
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    permissions = claude_permissions(settings)
    claude_env(settings)
    return path, settings, {key: permission_rules(permissions, key) for key in CLAUDE_KEYS}


def changes_to_bindings(core, claude, codex, identity):
    """Build every change before writing: {path: (new content, what drifted)}, in write order.

    `identity` holds the git variables that both files set in `env`, beside the repository's own.
    The template under `bindings/` holds exactly the generated Claude lists. The active file may
    hold repository entries beside them, so only the generated entries are compared there. The
    template on disk is also the record of the previous rendering, which tells a retired entry from
    a repository's, so it is written last: a refused write of the active file leaves that record.
    """
    root = core.parent
    template_base = core.relative_to(root) / "bindings"
    files = {}
    for base in (Path("."), template_base):
        try:
            files[base] = read_claude(root, base / CLAUDE)
        except ValueError as exc:
            raise ValueError(f"{base / CLAUDE}: {exc}") from exc
    previous = files[template_base][2]
    changes = {}
    for base, (path, settings, current) in files.items():
        wanted = claude
        if base != template_base:
            try:
                refuse_negated_rules(current, claude)
            except ValueError as exc:
                raise ValueError(f"{base / CLAUDE}: {exc}") from exc
            wanted = {key: merge_entries(current[key], previous[key], claude[key]) for key in CLAUDE_KEYS}
        env = claude_env(settings)
        unset = [name for name, value in identity.items() if env.get(name) != value]
        if current != wanted or unset:
            missing = [f"permissions.{key} lacks {rule}" for key in CLAUDE_KEYS
                       for rule in claude[key] if rule not in current[key]]
            missing += [f"env.{name} is not the agent account's" for name in unset]
            merged = {**settings, "env": {**env, **identity}, "permissions": {**claude_permissions(settings), **wanted}}
            changes[path] = (json.dumps(merged, ensure_ascii=False, indent=2) + "\n",
                             ", ".join(missing) or "its rules are not exactly the generated ones")
        codex_path = safe_path(root, base / CODEX)
        if not codex_path.exists() or codex_path.read_bytes() != codex.encode("utf-8"):
            changes[codex_path] = (codex, "not the generated file")
    return changes


def codex_config_drift(core, identity):
    """{file: message} for the Codex settings that do not carry the identity. The active file is the
    repository's own (permission profile, features), so nothing writes it; a repository without one
    adopts the core's template."""
    drift = {}
    for relative in (CODEX_CONFIG, core.relative_to(core.parent) / CODEX_TEMPLATE):
        path = safe_path(core.parent, relative)
        gaps = codex_identity_gaps(path.read_text(encoding="utf-8") if path.exists() else "", identity)
        if gaps:
            drift[relative] = f"[shell_environment_policy.set] lacks {', '.join(gaps)}"
    return drift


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
        identity = identity_env(safe_path(core, Path(IDENTITY)))
        changes = changes_to_bindings(core, *client_rules(rows), identity)
        fix = ("regenerate with PA's approval: python3 -B harness/lib/github_policy.py --write"
               if core.name == "harness" else f"restore the generated rules from {core.name}/bindings/")
        for path, (content, drift) in changes.items():
            relative = path.relative_to(core.parent)
            if args.check:
                print(f"{relative}: GitHub policy drift ({drift}); {fix}", file=sys.stderr)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                print(f"rendered {relative}")
        by_hand = codex_config_drift(core, identity)
        for relative, drift in by_hand.items():
            print(f"{relative}: agent identity drift ({drift}); copy the table from "
                  f"{core.name}/{CODEX_TEMPLATE.as_posix()} by hand", file=sys.stderr)
        # In a consumer this is a warning: the sync runs this check and cannot edit the repository's TOML,
        # so a failure would stop every sync there. githooks/pre-push still refuses the wrong identity.
        return int((bool(by_hand) and core.name == "harness") or (args.check and bool(changes)))
    except (ValueError, OSError) as exc:
        print(f"github-policy: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
