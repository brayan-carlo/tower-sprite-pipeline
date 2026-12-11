import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from transport_lock import (
    TransportLockError,
    acquire_lock,
    manifest_lock_path,
    release_lock,
    transport_lock,
)


class TransportLockTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.lock = self.root / ".job-state.lock"

    @contextlib.contextmanager
    def child(self, code):
        with subprocess.Popen(
            [sys.executable, "-B", "-c", code, str(self.lock)],
            cwd=Path(__file__).resolve().parent,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            try:
                yield process
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)

    def assert_locked(self):
        with self.assertRaises(TransportLockError) as blocked:
            acquire_lock(self.lock, timeout=0)
        self.assertEqual(blocked.exception.code, "TRANSPORT_LOCKED")

    def leave_dead_legacy_owner(self):
        code = """
from pathlib import Path
import os, sys
Path(sys.argv[1]).write_text(str(os.getpid()), encoding="ascii")
"""
        with self.child(code) as owner:
            self.assertEqual(owner.wait(timeout=5), 0)

    def test_manifest_uses_its_canonical_parent(self):
        folder = self.root / "folder"
        folder.mkdir()
        self.assertEqual(
            manifest_lock_path(folder / ".." / "run_manifest.json"),
            self.root / ".run_manifest.json.transport.lock",
        )

    def test_live_new_owner_and_mismatched_release_preserve_the_lease(self):
        with transport_lock(self.lock, timeout=0) as lease:
            before = self.lock.read_bytes()
            self.assert_locked()
            self.assertFalse(release_lock(self.lock, {**lease, "token": "0" * 32}))
            self.assertEqual(self.lock.read_bytes(), before)
        self.assertFalse(self.lock.exists())

    def test_prior_release_cannot_remove_a_successor(self):
        first = acquire_lock(self.lock)
        self.assertTrue(release_lock(self.lock, first))
        with transport_lock(self.lock) as second:
            self.assertNotEqual(first["token"], second["token"])
            self.assertFalse(release_lock(self.lock, first))
            self.assertEqual(json.loads(self.lock.read_bytes()), second)

    def test_pid_only_live_owner_and_ambiguous_metadata_block(self):
        for content in (f"{os.getpid()}\n".encode(), b"", b"broken", b'{"pid":123}', b"-1\n"):
            with self.subTest(content=content):
                self.lock.write_bytes(content)
                self.assert_locked()
                self.assertEqual(self.lock.read_bytes(), content)

    def test_a_symlink_is_never_read_or_reclaimed(self):
        target = self.root / "unrelated"
        target.write_text("unrelated", encoding="utf-8")
        try:
            self.lock.symlink_to(target)
        except OSError as error:
            self.skipTest(f"symlinks unavailable: {error}")
        self.assert_locked()
        self.assertTrue(self.lock.is_symlink())
        self.assertEqual(target.read_text(encoding="utf-8"), "unrelated")

    def test_a_directory_cannot_be_reclaimed_as_a_lock(self):
        self.lock.mkdir()
        self.assert_locked()
        self.assertTrue(self.lock.is_dir())

    def test_a_hard_killed_pid_only_owner_is_recovered(self):
        code = r"""
import os, pathlib, sys, time
with pathlib.Path(sys.argv[1]).open("x", encoding="ascii") as lock:
    lock.write(f"{os.getpid()}\n")
    lock.flush()
    os.fsync(lock.fileno())
    print("ready", flush=True)
    time.sleep(30)
"""
        with self.child(code) as owner:
            self.assertEqual(owner.stdout.readline().strip(), "ready")
            self.assert_locked()
            owner.kill()
            owner.wait(timeout=5)
            self.assertEqual(int(self.lock.read_bytes()), owner.pid)
        with transport_lock(self.lock) as recovered:
            self.assertEqual(recovered["pid"], os.getpid())
            self.assertEqual(json.loads(self.lock.read_bytes()), recovered)

    def test_two_recoverers_cannot_reclaim_the_same_dead_owner(self):
        self.leave_dead_legacy_owner()
        code = """
import sys
from transport_lock import TransportLockError, transport_lock
sys.stdin.readline()
try:
    with transport_lock(sys.argv[1], timeout=0.5):
        print("acquired", flush=True)
        sys.stdin.readline()
except TransportLockError:
    print("blocked", flush=True)
"""
        with self.child(code) as first, self.child(code) as second:
            for child in (first, second):
                child.stdin.write("go\n")
                child.stdin.flush()
            results = [child.stdout.readline().strip() for child in (first, second)]
            self.assertCountEqual(results, ["acquired", "blocked"])
            winner = (first, second)[results.index("acquired")]
            self.assertEqual(json.loads(self.lock.read_bytes())["pid"], winner.pid)
            winner.stdin.write("release\n")
            winner.stdin.flush()
            self.assertEqual(winner.wait(timeout=5), 0)
        self.assertFalse(self.lock.exists())

    def test_legacy_exclusive_create_can_win_the_atomic_publication_race(self):
        self.leave_dead_legacy_owner()
        link = os.link
        legacy = f"{os.getpid()}\n".encode()

        def legacy_wins(source, destination):
            with self.lock.open("xb") as file:
                file.write(legacy)
            link(source, destination)

        with patch("transport_lock.os.link", side_effect=legacy_wins):
            self.assert_locked()
        self.assertEqual(self.lock.read_bytes(), legacy)

    def test_interruption_before_publication_does_not_leave_an_empty_lock(self):
        code = """
import time, sys
from unittest.mock import patch
from transport_lock import acquire_lock
def pause_before_link(*args, **kwargs):
    print("ready", flush=True)
    time.sleep(30)
with patch("transport_lock.os.link", side_effect=pause_before_link):
    acquire_lock(sys.argv[1])
"""
        with self.child(code) as owner:
            self.assertEqual(owner.stdout.readline().strip(), "ready")
            owner.kill()
            owner.wait(timeout=5)
        self.assertFalse(self.lock.exists())
        with transport_lock(self.lock, timeout=0):
            self.assertTrue(self.lock.exists())


if __name__ == "__main__":
    unittest.main()
