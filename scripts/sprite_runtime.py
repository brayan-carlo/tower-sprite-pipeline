"""Resolve host-installed tools without taking commands or paths from a job."""
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess
import sys

from sheet_workflow_state import WorkflowError


def _host_environment():
    keys = ('SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'HOME', 'HOMEDRIVE', 'HOMEPATH')
    return {key: os.environ[key] for key in keys if key in os.environ}


def _on_path(name):
    filename = name + '.exe' if os.name == 'nt' else name
    for entry in os.get_exec_path():
        directory = Path(entry)
        if directory.is_absolute():
            candidate = directory / filename
            if candidate.is_file() and os.access(candidate, os.X_OK):
                yield candidate


@lru_cache(maxsize=8)
def _supported_node(executable, size, mtime_ns):
    # Recheck when the executable size or modification time changes.
    try:
        result = subprocess.run(
            [executable, '--version'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=_host_environment(), timeout=5,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired):
        return False
    match = re.fullmatch(rb'v(\d+)\.\d+\.\d+(?:[-+][\w.+-]+)?', result.stdout.strip())
    return result.returncode == 0 and match is not None and int(match[1]) >= 22


def resolve_node():
    """Return an absolute Node 22+ executable. An invalid override fails closed."""
    configured = os.environ.get('TOWER_SPRITE_NODE_EXE') or os.environ.get('TOWER_SPRITE_NODE')
    if configured:
        candidates = _on_path('node') if configured in ('node', 'node.exe') else [Path(configured)]
    else:
        filename = 'node.exe' if os.name == 'nt' else 'node'
        bundled = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin' / filename
        candidates = [*_on_path('node'), bundled]
    for candidate in candidates:
        if not candidate.is_absolute() or (os.name == 'nt' and candidate.suffix.lower() != '.exe'):
            continue
        try:
            executable = candidate.resolve(strict=True)
            stat = executable.stat()
        except (OSError, RuntimeError):
            continue
        if executable.is_file() and _supported_node(str(executable), stat.st_size, stat.st_mtime_ns):
            return str(executable)
    raise WorkflowError('NODE_RUNTIME_REQUIRED')


def transport_environment():
    """Pin the facade's interpreter, retaining the virtual environment's invocation path."""
    env = _host_environment()
    env['TOWER_SPRITE_PYTHON_EXE'] = sys.executable
    ffmpeg = os.environ.get('TOWER_SPRITE_FFMPEG_EXE') or next(_on_path('ffmpeg'), None)
    if ffmpeg:
        env['TOWER_SPRITE_FFMPEG_EXE'] = str(Path(ffmpeg).absolute())
    return env
