"""Check authored text (commit messages, PR bodies, comments) against policies.

Policies:
- no-attribution: no co-author, session, or generated-by lines for AI tools.
- plain-text: no em or en dashes and no emoji.
- commit-style: bare imperative subject, no type prefix, no trailing period.
"""
import re

DASHES = {"–": "en dash", "—": "em dash"}
ATTRIBUTION = re.compile(
    r"(?im)^\s*(co-authored-by|claude-session)\s*:"
    r"|generated\s+(with|by)\s+\[?(claude|codex|gemini|antigravity)"
    r"|claude\.ai/code|chatgpt\.com/codex"
)
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
TYPE_PREFIX = re.compile(r"^[A-Za-z]+(\([^)]*\))?!?:\s")
SUBJECT_WARN_LENGTH = 80


def lint_text(text, policies):
    errors = []
    if "no-attribution" in policies:
        match = ATTRIBUTION.search(text)
        if match:
            errors.append(f"AI attribution is not allowed: {match.group(0).strip()!r}")
    if "plain-text" in policies:
        for char, name in DASHES.items():
            if char in text:
                errors.append(f"Replace the {name} with a hyphen, comma, colon, or new sentence.")
        match = EMOJI.search(text)
        if match:
            errors.append(f"Remove the emoji {match.group(0)!r}.")
    return errors


def strip_git_comments(message):
    return "\n".join(line for line in message.splitlines() if not line.startswith("#")).strip()


def lint_commit_message(message, policies):
    """Return (errors, warnings) for one commit message."""
    errors = lint_text(message, policies)
    warnings = []
    subject = message.splitlines()[0] if message else ""
    if subject.startswith(("Merge ", "Revert ")):
        return errors, warnings
    if "commit-style" in policies:
        if TYPE_PREFIX.match(subject):
            errors.append(f"Use a bare imperative subject without a type prefix: {subject!r}")
        if subject.endswith("."):
            errors.append("Remove the period at the end of the subject.")
        if len(subject) > SUBJECT_WARN_LENGTH:
            warnings.append(f"The subject has {len(subject)} characters. Aim for {SUBJECT_WARN_LENGTH} or fewer.")
    return errors, warnings
