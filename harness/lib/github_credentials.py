"""Separate macOS Keychain items for approval-free reads and attended posting."""
import ctypes as C
import re
import subprocess
import sys

from github_http import Refusal

READER = b"github-harness-reader"
UPSTREAM = "github-upstream-token"
TOKEN = re.compile(r"[A-Za-z0-9_]{20,255}", re.ASCII)


def reader_token(owner=None):
    """Read a dedicated, read-only credential. Disable Security framework UI process-wide."""
    if sys.platform != "darwin":
        return None
    security = C.CDLL("/System/Library/Frameworks/Security.framework/Security")
    disallow = security.SecKeychainSetUserInteractionAllowed
    disallow.argtypes = [C.c_ubyte]
    disallow.restype = C.c_int32
    if disallow(0):
        raise Refusal("Could not disable interaction for the GitHub reader Keychain lookup.")
    read = security.SecKeychainFindGenericPassword
    read.argtypes = [C.c_void_p, C.c_uint32, C.c_char_p, C.c_uint32, C.c_char_p,
                     C.POINTER(C.c_uint32), C.POINTER(C.c_void_p), C.c_void_p]
    read.restype = C.c_int32
    length, value = C.c_uint32(), C.c_void_p()
    default = b"default"
    selected = owner.lower().encode("ascii") if owner else default
    for account in dict.fromkeys((selected, default)):
        if not read(None, len(READER), READER, len(account), account, C.byref(length), C.byref(value), None):
            break
    else:
        return None
    free = security.SecKeychainItemFreeContent
    free.argtypes = [C.c_void_p, C.c_void_p]
    try:
        token = C.string_at(value, length.value).decode("ascii", errors="replace")
        if not TOKEN.fullmatch(token) or not token.startswith("github_pat_"):
            raise Refusal("Configure the GitHub reader with its own fine-grained read-only token.")
        return token
    finally:
        free(None, value)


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
