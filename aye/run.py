"""Run one heavy command under a machine-wide lock with a memory floor and watchdog.

Several agents and harnesses share one small machine. This runner makes heavy
work take turns, refuses to start when free memory is low, and stops its own
process group before the machine runs out of memory.
"""
import fcntl
import os
import signal
import subprocess
import sys
import time

from aye import packs

POLL_SECONDS = 0.5
TERM_GRACE_SECONDS = 5
EXIT_LOW_MEMORY = 75
EXIT_KILLED = 137


def mem_available_mib():
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        return None
    return None


def lock_holder(path):
    """Describe the process that holds the lock, or return "" when the lock is free.

    The lock file keeps the last holder's note after it exits, so test the lock itself.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return handle.read().strip() or "holder unknown"
            fcntl.flock(handle, fcntl.LOCK_UN)
            return ""
    except OSError:
        return ""


def run(argv, config, project, allow_full=False):
    machine = config["machine"]
    argv, env_extra, errors = packs.prepare(argv, project, machine, allow_full)
    if errors:
        for error in errors:
            print(f"aye run: {error}", file=sys.stderr)
        return 2
    with open(machine["lock"], "a+", encoding="utf-8") as lock:
        _acquire(lock)
        available = mem_available_mib()
        if available is not None and available < machine["min_available_mib"]:
            print(f"aye run: only {available} MiB is free. The floor is {machine['min_available_mib']} MiB. "
                  "Stop idle servers or wait for other work to finish.", file=sys.stderr)
            return EXIT_LOW_MEMORY
        lock.seek(0)
        lock.truncate()
        lock.write(f"pid {os.getpid()}: {' '.join(argv)[:200]}\n")
        lock.flush()
        return _supervise(argv, {**os.environ, **env_extra}, machine["kill_below_mib"])


def _acquire(lock):
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"aye run: waiting for the machine lock ({_note(lock)})", file=sys.stderr)
        fcntl.flock(lock, fcntl.LOCK_EX)


def _note(lock):
    lock.seek(0)
    return lock.read().strip() or "holder unknown"


def _supervise(argv, env, kill_below_mib):
    process = subprocess.Popen(argv, env=env, start_new_session=True)
    killed = False
    try:
        while not _exited(process.pid):
            available = mem_available_mib()
            if not killed and available is not None and available < kill_below_mib:
                print(f"aye run: free memory fell to {available} MiB. Stopping the command.", file=sys.stderr)
                _stop_group(process.pid)
                killed = True
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        _stop_group(process.pid)
        killed = True
    _signal_group(process.pid, signal.SIGTERM)
    code = process.wait()
    return EXIT_KILLED if killed else code


def _exited(pid):
    """Check exit without reaping, so the group id stays valid for cleanup."""
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def _stop_group(pgid):
    _signal_group(pgid, signal.SIGTERM)
    deadline = time.monotonic() + TERM_GRACE_SECONDS
    while time.monotonic() < deadline and not _exited(pgid):
        time.sleep(POLL_SECONDS)
    _signal_group(pgid, signal.SIGKILL)


def _signal_group(pgid, sig):
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass
