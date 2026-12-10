"""Stack packs: resource rules for heavy toolchains on a small machine.

A project turns a pack on with "packs": ["dotnet"] in the overlay config.
"""
import os
import re
from pathlib import Path

DOTNET_HEAVY = {"build", "test", "publish", "pack", "restore", "run", "format", "clean"}
DOTNET_SERIAL_FLAGS = {
    "build": ["-m:1", "-nodeReuse:false", "--disable-build-servers", "-p:UseSharedCompilation=false"],
    "test": ["-m:1", "-nodeReuse:false", "--disable-build-servers", "-p:UseSharedCompilation=false"],
    "publish": ["-m:1", "-nodeReuse:false", "--disable-build-servers", "-p:UseSharedCompilation=false"],
    "pack": ["-m:1", "-nodeReuse:false", "--disable-build-servers", "-p:UseSharedCompilation=false"],
    "restore": ["-m:1", "-nodeReuse:false", "--disable-build-servers"],
}
FOCUSED_FILTER = re.compile(r"FullyQualifiedName~[\w.]+")


def enabled(project, name):
    return bool(project) and name in project.get("packs", [])


def check_direct(argv, project):
    """Findings for a heavy command that an agent runs without `aye run`."""
    tool = os.path.basename(argv[0])
    if tool == "dotnet" and enabled(project, "dotnet") and len(argv) > 1 and argv[1] in DOTNET_HEAVY:
        return ["Run heavy .NET commands as `aye run dotnet ...`. It takes the machine lock, "
                "checks free memory, and limits parallel build work."]
    return []


def prepare(argv, project, machine, allow_full=False):
    """Return (argv, env additions, errors) for a command that `aye run` starts."""
    if os.path.basename(argv[0]) == "dotnet" and enabled(project, "dotnet"):
        return _prepare_dotnet(argv, project, machine, allow_full)
    return argv, {}, []


def _prepare_dotnet(argv, project, machine, allow_full):
    env = {
        "DOTNET_PROCESSOR_COUNT": str(machine["cpu"]),
        "MSBUILDDISABLENODEREUSE": "1",
        "DOTNET_CLI_DO_NOT_USE_MSBUILD_SERVER": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_NOLOGO": "1",
    }
    local_sdk = Path.home() / ".dotnet"
    if local_sdk.is_dir():
        env["PATH"] = f"{local_sdk}{os.pathsep}{os.environ.get('PATH', '')}"
    sub = argv[1] if len(argv) > 1 else ""
    errors = _check_test_filter(argv, project) if sub == "test" and not allow_full else []
    missing = [flag for flag in DOTNET_SERIAL_FLAGS.get(sub, []) if flag not in argv]
    return argv[:2] + missing + argv[2:], env, errors


def _check_test_filter(argv, project):
    filters = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--filter"]
    filters += [a.split("=", 1)[1] for a in argv if a.startswith("--filter=")]
    if len(filters) != 1:
        return ["Give exactly one `--filter FullyQualifiedName~<Class>`. "
                "The full suite runs in CI. Use `aye run --allow-full` only when the owner allows it."]
    value = filters[0]
    if not FOCUSED_FILTER.fullmatch(value):
        return [f"Use one class filter, such as FullyQualifiedName~MyTests, with no `|` or `&`: {value!r}"]
    heavy = [word for word in project.get("heavy_test_filters", []) if word in value]
    if heavy:
        return [f"Tests matching {heavy} run out of memory on this machine. Leave them to CI."]
    return []
