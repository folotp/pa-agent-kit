"""Separate macOS Keychain items for approval-free reads and attended posting."""
import re
import subprocess
import sys

from github_http import Refusal

UPSTREAM = "github-upstream-token"
TOKEN = re.compile(r"[A-Za-z0-9_]{20,255}", re.ASCII)


def upstream_token(account):
    """One value read. A denial or timeout never releases a value to the caller."""
    if sys.platform != "darwin":
        raise Refusal("Upstream publication needs PA's attended macOS Keychain.")
    try:
        result = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-a", account, "-s", UPSTREAM, "-w"],
            stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refusal("Upstream Keychain read denied or unavailable. No submission was sent.") from exc
    token = result.stdout.decode("ascii", errors="replace").strip()
    if not TOKEN.fullmatch(token) or not token.startswith("ghp_"):
        raise Refusal("The upstream item must contain an expiring classic token with public_repo.")
    return token
