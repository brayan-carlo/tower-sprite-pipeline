"""Local transport leases shared by the Python and Node workflows."""

from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile
import time


class TransportLockError(RuntimeError):
    def __init__(self, code="TRANSPORT_LOCKED"):
        super().__init__(code)
        self.code = code


_LEGACY_NAMES = {".job-state.lock", ".download.lock"}
_LEGACY_PID = re.compile(rb"([1-9][0-9]{0,9})(?:\r?\n)?")
_LEASE_BYTES = re.compile(rb'\{"pid":([1-9][0-9]{0,9}),"token":"([0-9a-f]{32})"\}\n')
_TOKEN = re.compile(r"[0-9a-f]{32}")
_MAX_LOCK_BYTES = 128
_MAX_REQUEST_BYTES = 16_384
_CONTENTION = {errno.EACCES, errno.EAGAIN, errno.EDEADLK}


def manifest_lock_path(manifest_path):
    manifest = Path(manifest_path)
    return manifest.parent.resolve() / f".{manifest.name}.transport.lock"


def _canonical_path(lock_path):
    candidate = Path(lock_path)
    if candidate.name in ("", ".."):
        raise TransportLockError()
    return candidate.parent.resolve(strict=True) / candidate.name


def _valid_pid(pid):
    return type(pid) is int and 0 < pid < 2**31


def _valid_lease(lease):
    return (isinstance(lease, dict) and set(lease) == {"pid", "token"}
            and _valid_pid(lease["pid"]) and isinstance(lease["token"], str)
            and _TOKEN.fullmatch(lease["token"]) is not None)


def _windows_owner_is_dead(pid):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_process = kernel.OpenProcess
    open_process.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    open_process.restype = wintypes.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    wait.restype = wintypes.DWORD
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL

    handle = open_process(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        # With a validated positive PID, ERROR_INVALID_PARAMETER means there
        # is no process at this PID. Access denied and other errors are unknown.
        return ctypes.get_last_error() == 87
    try:
        return wait(handle, 0) == 0  # WAIT_OBJECT_0: the process is terminated.
    finally:
        close(handle)


def _owner_is_dead(pid):
    if pid == os.getpid():
        return False
    if os.name == "nt":
        return _windows_owner_is_dead(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except OSError:
        pass
    return False


def _regular(info):
    return stat.S_ISREG(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _identity(info):
    return info.st_dev, info.st_ino


def _assert_regular(path):
    info = path.lstat()
    if not _regular(info):
        raise TransportLockError()
    return info


def _open_regular(path, flags):
    try:
        before = _assert_regular(path)
    except FileNotFoundError:
        before = None
    descriptor = os.open(
        path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0), 0o600,
    )
    try:
        opened = os.fstat(descriptor)
        after = _assert_regular(path)
        if (not _regular(opened) or _identity(opened) != _identity(after)
                or (before is not None and _identity(before) != _identity(after))):
            raise TransportLockError()
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _wait_until(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TransportLockError()
    time.sleep(min(remaining, 0.01))


def _try_gate(descriptor):
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def _gate(path, deadline):
    # Keep the gate's file identity stable. The operating system releases its
    # byte-range/advisory lock when the descriptor or process closes.
    gate_path = path.with_name(path.name + ".gate")
    descriptor = _open_regular(gate_path, os.O_RDWR | os.O_CREAT)
    try:
        while True:
            try:
                _try_gate(descriptor)
                break
            except OSError as error:
                if error.errno not in _CONTENTION:
                    raise
                _wait_until(deadline)
        if _identity(os.fstat(descriptor)) != _identity(_assert_regular(gate_path)):
            raise TransportLockError()
        yield
    finally:
        os.close(descriptor)


def _read_owner(path):
    try:
        descriptor = _open_regular(path, os.O_RDONLY)
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, "rb") as file:
        data = file.read(_MAX_LOCK_BYTES + 1)
        identity = _identity(os.fstat(file.fileno()))
    lease_match = _LEASE_BYTES.fullmatch(data)
    if lease_match and _valid_pid(pid := int(lease_match[1])):
        return {"pid": pid, "token": lease_match[2].decode("ascii")}, identity
    legacy_match = _LEGACY_PID.fullmatch(data) if path.name in _LEGACY_NAMES else None
    if legacy_match and _valid_pid(pid := int(legacy_match[1])):
        return {"pid": pid}, identity
    raise TransportLockError()


def _sync_directory(directory):
    if os.name == "nt":
        return
    try:
        descriptor = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except OSError:
        pass


def _remove(path, identity):
    if _identity(_assert_regular(path)) != identity:
        raise TransportLockError()
    path.unlink()
    _sync_directory(path.parent)


def _publish(path, lease):
    descriptor, temporary = tempfile.mkstemp(prefix=".transport-lock.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(json.dumps(lease, separators=(",", ":")).encode("ascii") + b"\n")
            file.flush()
            os.fsync(file.fileno())
        # A pre-update writer may create its PID file after recovery. A hard
        # link publishes the complete lease only when the final name is free.
        os.link(temporary, path)
        _sync_directory(path.parent)
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass


def acquire_lock(lock_path, *, owner_pid=None, timeout=2.0):
    owner_pid = os.getpid() if owner_pid is None else owner_pid
    if (not _valid_pid(owner_pid) or type(timeout) not in (int, float)
            or not 0 <= timeout <= 60):
        raise TransportLockError()
    deadline = time.monotonic() + timeout
    lease = {"pid": owner_pid, "token": secrets.token_hex(16)}
    try:
        path = _canonical_path(lock_path)
        while True:
            with _gate(path, deadline):
                owner = _read_owner(path)
                if owner is not None and _owner_is_dead(owner[0]["pid"]):
                    _remove(path, owner[1])
                    owner = None
                if owner is None:
                    if _owner_is_dead(owner_pid):
                        raise TransportLockError()
                    try:
                        _publish(path, lease)
                    except FileExistsError:
                        pass
                    else:
                        return lease
            _wait_until(deadline)
    except (OSError, ValueError, RuntimeError) as error:
        if isinstance(error, TransportLockError):
            raise
        raise TransportLockError() from error


def release_lock(lock_path, lease):
    if not _valid_lease(lease):
        return False
    try:
        path = _canonical_path(lock_path)
        with _gate(path, time.monotonic() + 2):
            owner = _read_owner(path)
            if owner is None or owner[0] != lease:
                return False
            _remove(path, owner[1])
            return True
    except (OSError, ValueError, RuntimeError):
        return False


@contextmanager
def transport_lock(lock_path, *, timeout=2.0):
    lease = acquire_lock(lock_path, timeout=timeout)
    try:
        yield lease
    finally:
        release_lock(lock_path, lease)


def _unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate key")
    return value


def _reject_constant(_name):
    raise ValueError("nonfinite JSON value")


def _cli():
    try:
        body = sys.stdin.buffer.read(_MAX_REQUEST_BYTES + 1)
        if len(body) > _MAX_REQUEST_BYTES:
            raise TransportLockError()
        request = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        if not isinstance(request, dict) or not isinstance(request.get("lock_path"), str):
            raise TransportLockError()
        lock_path = request["lock_path"]
        if not Path(lock_path).is_absolute() or "\0" in lock_path:
            raise TransportLockError()
        if set(request) == {"action", "lock_path", "owner_pid", "timeout"} and request["action"] == "acquire":
            if request["owner_pid"] != os.getppid():
                raise TransportLockError()
            lease = acquire_lock(lock_path, owner_pid=request["owner_pid"], timeout=request["timeout"])
            result = {"lease": lease}
        elif set(request) == {"action", "lock_path", "lease"} and request["action"] == "release":
            lease = request["lease"]
            released = _valid_lease(lease) and lease["pid"] == os.getppid() and release_lock(lock_path, lease)
            result = {"released": released}
        else:
            raise TransportLockError()
    except (TypeError, ValueError, TransportLockError):
        print('{"error":"TRANSPORT_LOCKED"}')
        return 2
    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
