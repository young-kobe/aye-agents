"""Stop private data from reaching a public repo.

Generic patterns catch email addresses, home paths, private IPv4 addresses, and
private keys. The overlay adds exact private strings (host aliases, names)
under "public_guard": {"forbid": [...]}, so the public repo never lists them.
"""
import re
import subprocess

GENERIC = {
    "email address": re.compile(r"[\w.+-]+@(?!example\.(com|org)\b)[\w-]+\.[\w.-]+"),
    "home path": re.compile(r"/(home|Users)/(?!user\b|you\b|me\b)[a-z][\w-]*/"),
    "private IPv4 address": re.compile(r"\b(10\.\d+|192\.168|172\.(1[6-9]|2\d|3[01]))\.\d+\.\d+\b"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
ALLOWED_EMAILS = {"noreply@github.com", "git@github.com"}
ALLOW_MARKER = "aye-public: allow"


def scan_text(text, forbid):
    """Scan text for private data. A line with the allow marker is skipped, for deliberate test fixtures."""
    text = "\n".join(line for line in text.splitlines() if ALLOW_MARKER not in line)
    findings = []
    for label, pattern in GENERIC.items():
        for match in pattern.finditer(text):
            if match.group(0) not in ALLOWED_EMAILS:
                findings.append(f"{label}: {match.group(0)!r}")
    findings += [f"private string from the overlay: {word!r}" for word in forbid
                 if re.search(rf"(?<![\w.-]){re.escape(word)}(?![\w-])", text, re.IGNORECASE)]
    return findings


def scan_staged(config):
    forbid = config["public_guard"]["forbid"]
    names = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines()
    findings = []
    for name in names:
        content = _git("show", f":{name}")
        findings += [f"{name}: {finding}" for finding in scan_text(content, forbid)]
    return findings


def scan_tracked(config):
    forbid = config["public_guard"]["forbid"]
    findings = []
    for name in _git("ls-files").splitlines():
        try:
            with open(name, encoding="utf-8") as handle:
                content = handle.read()
        except (OSError, UnicodeDecodeError):
            continue
        findings += [f"{name}: {finding}" for finding in scan_text(content, forbid)]
    return findings


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False).stdout
