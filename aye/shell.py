"""Split a shell command line into simple commands, without running it.

This is a best-effort parser for guardrails, not a full shell. It splits on
;, &&, ||, |, and unquoted newlines, strips common wrappers (env, sudo,
timeout, flock, nice), and recurses into `bash -c` and `sh -c` strings.
"""
import shlex

SEPARATORS = {";", "&&", "||", "|", "&", "\n", "(", ")"}
SIMPLE_WRAPPERS = {"sudo", "nice", "nohup", "time", "command", "exec", "stdbuf"}
SHELLS = {"bash", "sh", "zsh"}


def segments(command):
    """Return a list of argv lists, one for each simple command."""
    result = []
    for argv in _split(command):
        argv = _strip_wrappers(argv)
        if len(argv) >= 3 and argv[0] in SHELLS and argv[1] == "-c":
            result.extend(segments(argv[2]))
        elif argv:
            result.append(argv)
    return result


def _split(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return [command.split()]
    current, out = [], []
    for token in tokens:
        if token in SEPARATORS or set(token) <= set(";&|\n"):
            out.append(current)
            current = []
        else:
            current.append(token)
    out.append(current)
    return [argv for argv in out if argv]


def _strip_wrappers(argv):
    while argv:
        head = argv[0]
        if "=" in head and not head.startswith("-") and head.split("=", 1)[0].isidentifier():
            argv = argv[1:]
        elif head in SIMPLE_WRAPPERS:
            argv = argv[1:]
        elif head == "env":
            argv = _skip_options(argv[1:], takes_value={"-u"})
        elif head == "timeout":
            argv = _skip_options(argv[1:], takes_value={"-s", "-k"})[1:]
        elif head == "flock":
            argv = _skip_options(argv[1:], takes_value={"-w", "-E"})[1:]
        else:
            return argv
    return argv


def _skip_options(argv, takes_value):
    index = 0
    while index < len(argv) and argv[index].startswith("-"):
        index += 2 if argv[index] in takes_value else 1
    return argv[index:]
