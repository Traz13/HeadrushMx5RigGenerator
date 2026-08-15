"""Detects a HeadRush MX5 mounted as a USB mass-storage drive on Windows.

The MX5, when set to USB Transfer mode, mounts as a drive with a fixed
top-level folder layout (Rigs/, Blocks/, Setlists/, ...). We identify it by
that folder signature rather than a volume label, since the label isn't
guaranteed to be stable across units or reformats.

Note: Windows reports the MX5's DriveType as FIXED, not REMOVABLE (confirmed
via `Get-Volume`), so both types are scanned - relying on DRIVE_REMOVABLE
alone misses it.
"""

import ctypes
import string
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QObject, QTimer, Signal

DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3
SCANNABLE_DRIVE_TYPES = (DRIVE_REMOVABLE, DRIVE_FIXED)
SIGNATURE_DIRS = ("Rigs", "Blocks", "Setlists")
POLL_INTERVAL_MS = 2000


def _candidate_drives() -> List[Path]:
    bitmask = ctypes.windll.kernel32.GetLogicalDrives()
    drives = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not bitmask & (1 << i):
            continue
        root = f"{letter}:\\"
        if ctypes.windll.kernel32.GetDriveTypeW(root) in SCANNABLE_DRIVE_TYPES:
            drives.append(Path(root))
    return drives


def find_mx5_drive() -> Optional[Path]:
    for root in _candidate_drives():
        if all((root / name).is_dir() for name in SIGNATURE_DIRS):
            return root
    return None


class Mx5DeviceWatcher(QObject):
    """Polls for a connected MX5 and emits `changed` when it appears/disappears."""

    changed = Signal(object)  # Optional[Path]

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._drive: Optional[Path] = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._timer.start(POLL_INTERVAL_MS)
        self._poll()

    @property
    def drive(self) -> Optional[Path]:
        return self._drive

    def _poll(self) -> None:
        found = find_mx5_drive()
        if found != self._drive:
            self._drive = found
            self.changed.emit(found)
