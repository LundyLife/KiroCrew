"""Windows drive C behind a WSL gateway, for :func:`kiro_crew.resource_status.temp_headroom_lines`.

A WSL 2 distro's disk is a sparse VHD that reports its virtual size, so the report
reads the Windows drive that stores it too. The reading itself is
:func:`kiro_crew.resource_status.temp_headroom`, looked up at call time.
"""

from __future__ import annotations

import os
import threading
from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kiro_crew.resource_status import TempHeadroom


#: Where WSL mounts Windows drive C, which holds a WSL 2 distro's disk by default.
_WSL_HOST_DRIVE = "/mnt/c"
#: How long one ``resource_status`` call waits for that drive's reading. It is a
#: drvfs mount the Windows side serves, which can stop answering; main never read it.
_WSL_HOST_DRIVE_WAIT_SECS = 1.0
#: The drive read still running from an earlier call, with the box its reading lands
#: in: a later call waits on it again rather than starting another, and takes its
#: reading once it lands.
_wsl_drive_read: tuple[threading.Thread, list[TempHeadroom | None]] | None = None
_wsl_drive_read_lock = threading.Lock()


def _read_wsl_host_drive(box: list[TempHeadroom | None]) -> None:
    """Thread body: drive C's reading into *box*, or None when it is not a mount."""
    try:
        mounted = os.path.ismount(_WSL_HOST_DRIVE)
        from kiro_crew import resource_status  # at call time: it imports this module

        box.append(resource_status.temp_headroom(_WSL_HOST_DRIVE) if mounted else None)
    except Exception:  # a failed read is no reading, never a crash of the report
        box.append(None)


def _wsl_host_drive_reading() -> tuple[bool, TempHeadroom | None]:
    """``(answered, reading)`` for drive C, waiting at most the drive wait."""
    global _wsl_drive_read
    with _wsl_drive_read_lock:
        pending = _wsl_drive_read
        if pending is None:
            box: list[TempHeadroom | None] = []
            thread = threading.Thread(
                target=_read_wsl_host_drive, args=(box,), name="wsl-host-drive", daemon=True
            )
            try:
                thread.start()
            except RuntimeError:  # no thread to spare: report the drive as unread
                return False, None
            pending = _wsl_drive_read = (thread, box)
    thread, box = pending
    thread.join(_WSL_HOST_DRIVE_WAIT_SECS)
    if thread.is_alive():
        return False, None
    with _wsl_drive_read_lock:
        if _wsl_drive_read is pending:
            _wsl_drive_read = None
    return True, (box[0] if box else None)


def wsl_host_drive_lines() -> list[str]:
    """Under WSL, Windows drive C: its row, then guidance when it is low.

    A WSL 2 distro's disk is a sparse VHD that reports its 1 TB virtual size, so the
    guest roots read as free while the Windows drive that stores the VHD fills, and
    then every write inside the distro fails. Empty off WSL or when ``/mnt/c`` is
    not a mount. The read runs in its own thread and is waited on for at most
    :data:`_WSL_HOST_DRIVE_WAIT_SECS`, so a drive that stops answering gives a
    "not answering" row rather than holding the call. shortcut: reads drive C, where
    WSL stores a distro by default; read the VHD's drive through interop if distros
    on other drives need it.
    """
    from kiro_crew.sandbox_probe import is_wsl

    if not is_wsl():
        return []
    answered, reading = _wsl_host_drive_reading()
    if not answered:
        return [f"  {_WSL_HOST_DRIVE} (Windows drive C): not answering"]
    if reading is None:
        return []
    # Space only: NTFS keeps no inode limit, so an inode figure drvfs reports is not one.
    space = replace(reading, counts_inodes=False)
    lines = [f"  {_WSL_HOST_DRIVE} (Windows drive C): {space.text()}"]
    if reading.low_space:
        lines.append(
            "\nGuidance: Windows drive C is low. When this WSL distro's disk is stored "
            "there, as it is by default, every write inside the distro fails once the "
            "drive fills, so free space on drive C from Windows before test runs or builds."
        )
    return lines
