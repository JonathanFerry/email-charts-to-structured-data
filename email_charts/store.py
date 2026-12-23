"""Append-only JSON-lines files that survive crashes, plus the workspace lock.

What can go wrong, and what happens:
- a write is cut off (crash, power cut): the last line is incomplete. It is ignored when reading and moved
  to `<file>.recovered` by the next write, so it can never end up in the middle of the file.
- a line elsewhere is damaged: nothing here causes that, so the tool stops and names the line. Skipping
  it silently would lose a paid-for reading. `email-charts repair` sets such lines aside, on request.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections.abc import Callable
from types import TracebackType

from .errors import InvalidAnswer, WorkspaceError
from .schema import Json

Check = Callable[[Json], bool]
_lock = threading.Lock()


def _parse(line: bytes) -> Json | None:
    try:
        row = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    return row if isinstance(row, dict) else None


def _split(data: bytes) -> tuple[list[bytes], bytes]:
    """The finished lines, and whatever follows the last line break."""
    *lines, tail = data.split(b"\n")
    return lines, tail


def _bytes(path: str) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        return b""
    except OSError as e:
        raise WorkspaceError(f"cannot read {os.path.basename(path)}: {type(e).__name__}") from e


def _damaged(path: str, line: int) -> WorkspaceError:
    return WorkspaceError(
        f"{os.path.basename(path)} is damaged at line {line}. Nothing was changed. Restore the file "
        "from a backup, or run `email-charts repair` to set the damaged lines aside."
    )


def load(path: str, check: Check | None = None) -> list[Json]:
    lines, tail = _split(_bytes(path))
    rows = []
    for n, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        row = _parse(line)
        if row is None or (check and not passes(check, row)):
            raise _damaged(path, n)
        rows.append(row)
    last = _parse(tail) if tail.strip() else None
    if last is not None:  # complete, only the line break is missing
        if check and not passes(check, last):
            raise _damaged(path, len(lines) + 1)
        rows.append(last)
    return rows


def passes(check: Check, row: Json) -> bool:
    try:
        return bool(check(row))
    except (KeyError, TypeError, AttributeError, ValueError, IndexError, InvalidAnswer):
        return False


def append(path: str, row: Json) -> None:
    """Add one row and make sure it has reached the disk before returning."""
    line = json.dumps(row, ensure_ascii=False).encode("utf-8", "replace") + b"\n"
    try:
        with _lock:
            _mend_tail(path)
            with open(path, "ab", opener=_private) as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
    except OSError as e:  # a full disk, or a folder that can't be written
        raise WorkspaceError(f"cannot write {os.path.basename(path)}: {type(e).__name__}") from e


def _private(path: str, flags: int) -> int:
    """Create files closed to other accounts."""
    return os.open(path, flags, 0o600)


def _mend_tail(path: str) -> None:
    """Make the file end in a line break: finish a complete last line, set an incomplete one aside."""
    try:
        with open(path, "rb+") as fh:
            size = fh.seek(0, os.SEEK_END)
            if not size:
                return
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) == b"\n":
                return
            fh.seek(0)
            data = fh.read()
            tail = _split(data)[1]
            if _parse(tail) is not None:
                fh.seek(0, os.SEEK_END)
                fh.write(b"\n")
                return
            _set_aside(path, [tail])
            fh.truncate(size - len(tail))
    except FileNotFoundError:
        return


def _set_aside(path: str, lines: list[bytes]) -> None:
    with open(path + ".recovered", "ab", opener=_private) as fh:
        fh.write(b"".join(line + b"\n" for line in lines))
        fh.flush()
        os.fsync(fh.fileno())


def repair(path: str, check: Check | None = None) -> int:
    """Move damaged lines to `<file>.recovered`. Returns how many. Good lines are kept byte for byte."""
    lines, tail = _split(_bytes(path))
    if tail.strip():
        lines.append(tail)
    good: list[bytes] = []
    bad: list[bytes] = []
    for line in lines:
        if not line.strip():
            continue
        row = _parse(line)
        (good if row is not None and (not check or passes(check, row)) else bad).append(line)
    if bad:
        _set_aside(path, bad)
        write(path, b"".join(line + b"\n" for line in good))
    return len(bad)


def write(path: str, data: bytes | str, mode: int = 0o600) -> None:
    """Replace a file in one step: readers see the old version or the new one, never half of it."""
    data = data.encode("utf-8", "replace") if isinstance(data, str) else data
    part = f"{path}.{os.getpid()}.part"
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), mode)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        for wait in (0.05, 0.2, 0.5, None):
            try:
                os.replace(part, path)
                break
            except PermissionError:  # Windows, while another program has the file open
                if wait is None:
                    raise
                time.sleep(wait)
    except BaseException:
        if os.path.exists(part):
            os.unlink(part)
        raise


if sys.platform == "win32":  # pragma: no cover - exercised by the Windows CI job
    import msvcrt

    def _try_lock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _try_lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


class WorkspaceLock:
    """One run at a time per workspace. The system releases it if the run crashes."""

    def __init__(self, workspace: str) -> None:
        self.path = os.path.join(workspace, ".lock")
        self.fd: int | None = None

    def __enter__(self) -> WorkspaceLock:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            _try_lock(fd)
        except OSError:
            os.close(fd)
            raise WorkspaceError(
                "another email-charts run is using this workspace. Wait for it to finish."
            ) from None
        self.fd = fd
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        if self.fd is not None:
            os.close(self.fd)  # closing releases the lock
            self.fd = None
