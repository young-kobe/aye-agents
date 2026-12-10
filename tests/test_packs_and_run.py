import fcntl
import os
import time
import unittest
from unittest import mock

from aye import packs, run
from aye.config import load

PROJECT = {"name": "proj", "packs": ["dotnet"], "heavy_test_filters": ["Publish"]}
MACHINE = {"cpu": 4}


class DotnetPackTests(unittest.TestCase):
    def test_build_gets_serial_flags_so_one_build_fits_in_memory(self):
        argv, env, errors = packs.prepare(["dotnet", "build", "X.slnx", "-c", "Release"], PROJECT, MACHINE)
        self.assertEqual([], errors)
        self.assertEqual(["dotnet", "build"], argv[:2])
        for flag in ("-m:1", "-nodeReuse:false", "--disable-build-servers", "-p:UseSharedCompilation=false"):
            self.assertIn(flag, argv)
        self.assertEqual("1", env["MSBUILDDISABLENODEREUSE"])
        self.assertEqual("4", env["DOTNET_PROCESSOR_COUNT"])

    def test_flags_are_not_added_twice(self):
        argv, _, _ = packs.prepare(["dotnet", "build", "-m:1"], PROJECT, MACHINE)
        self.assertEqual(1, argv.count("-m:1"))

    def test_tests_need_exactly_one_focused_class_filter(self):
        ok = ["dotnet", "test", "--filter", "FullyQualifiedName~Votes.TallyTests"]
        self.assertEqual([], packs.prepare(ok, PROJECT, MACHINE)[2])
        self.assertTrue(packs.prepare(["dotnet", "test"], PROJECT, MACHINE)[2])
        self.assertTrue(packs.prepare(["dotnet", "test", "--filter", "FullyQualifiedName~A|FullyQualifiedName~B"],
                                      PROJECT, MACHINE)[2])

    def test_known_out_of_memory_tests_stay_in_ci(self):
        argv = ["dotnet", "test", "--filter", "FullyQualifiedName~PublishReleaseTests"]
        self.assertTrue(packs.prepare(argv, PROJECT, MACHINE)[2])

    def test_full_suite_is_allowed_only_with_explicit_flag(self):
        self.assertEqual([], packs.prepare(["dotnet", "test"], PROJECT, MACHINE, allow_full=True)[2])


class BoundedRunnerTests(unittest.TestCase):
    def test_refuses_to_start_below_the_memory_floor(self):
        with mock.patch.object(run, "mem_available_mib", return_value=500):
            self.assertEqual(run.EXIT_LOW_MEMORY, run.run(["true"], load(), None))

    def test_returns_the_command_exit_code(self):
        with mock.patch.object(run, "mem_available_mib", return_value=4000):
            self.assertEqual(3, run.run(["sh", "-c", "exit 3"], load(), None))

    def test_stops_the_whole_process_group_when_memory_runs_low(self):
        readings = iter([4000] + [4000] * 2 + [100] * 100)
        started = time.monotonic()
        with mock.patch.object(run, "mem_available_mib", side_effect=lambda: next(readings)):
            code = run.run(["sh", "-c", "sleep 30 & sleep 30"], load(), None)
        self.assertEqual(run.EXIT_KILLED, code)
        self.assertLess(time.monotonic() - started, 15)

    def test_shows_the_holder_only_while_the_lock_is_held_so_status_is_not_stale(self):
        lock = load()["machine"]["lock"]
        with mock.patch.object(run, "mem_available_mib", return_value=4000):
            run.run(["true"], load(), None)
        self.assertEqual("", run.lock_holder(lock))
        with open(lock, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.assertIn(f"pid {os.getpid()}", run.lock_holder(lock))
