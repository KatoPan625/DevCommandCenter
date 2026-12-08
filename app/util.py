"""The single subprocess helper used by the whole app."""
import os
import shutil
import subprocess

from fastapi import HTTPException

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
MAX_OUT = 64 * 1024


def tail(text: str) -> str:
    """Keep only the last MAX_OUT characters of command output."""
    return text[-MAX_OUT:]


def exe(name: str) -> str:
    """Resolve an executable on PATH (handles code.cmd, npm.cmd) or raise 503."""
    path = shutil.which(name)
    if not path:
        raise HTTPException(503, f"{name} not found on PATH")
    return path


def run(args: list[str], cwd=None, timeout: float = 30, env=None) -> subprocess.CompletedProcess:
    """Run a command without a shell. Missing tool -> 503, timeout -> 504."""
    try:
        return subprocess.run(
            [exe(args[0]), *args[1:]],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, f"{args[0]} timed out after {timeout}s")
    except OSError as e:  # FileNotFoundError, bad cwd, ...
        raise HTTPException(503, f"{args[0]} could not start: {e}")
