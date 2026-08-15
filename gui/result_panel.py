"""Shows a generated rig: name, path, quick actions, and its signal chain.
Reused by both the Generate tab (right after a run) and the History tab
(when an existing rig is selected).
"""

import json
import shutil
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui.mx5_device import Mx5DeviceWatcher


class ResultPanel(QGroupBox):
    def __init__(
        self,
        device_watcher: Optional[Mx5DeviceWatcher] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__("Result", parent)

        self._rig_path: Optional[str] = None
        self._device_watcher = device_watcher

        self._name_label = QLabel()
        self._name_label.setStyleSheet("font-weight: 600; font-size: 13pt;")
        self._path_label = QLabel()
        self._path_label.setWordWrap(True)
        self._path_label.setStyleSheet("color: #9aa0a6;")

        open_button = QPushButton("Open Containing Folder")
        open_button.clicked.connect(self._open_folder)
        copy_button = QPushButton("Copy Path")
        copy_button.clicked.connect(self._copy_path)
        self._mx5_button = QPushButton("Send to MX5")
        self._mx5_button.setEnabled(False)
        self._mx5_button.clicked.connect(self._send_to_mx5)

        if self._device_watcher is not None:
            self._device_watcher.changed.connect(self._on_device_changed)
            self._on_device_changed(self._device_watcher.drive)
        else:
            self._mx5_button.setToolTip("Hardware connection detection is planned but not implemented yet")

        actions = QHBoxLayout()
        actions.addWidget(open_button)
        actions.addWidget(copy_button)
        actions.addWidget(self._mx5_button)
        actions.addStretch(1)

        self._chain_label = QLabel("Signal chain")
        self._chain_label.setStyleSheet("color: #9aa0a6; font-size: 9pt;")
        self._chain_list = QListWidget()
        self._chain_list.setMaximumHeight(160)

        layout = QVBoxLayout(self)
        layout.addWidget(self._name_label)
        layout.addWidget(self._path_label)
        layout.addLayout(actions)
        layout.addWidget(self._chain_label)
        layout.addWidget(self._chain_list)

    def set_result(self, rig_path: str, spec_path: Optional[str]) -> None:
        self._rig_path = rig_path
        self._path_label.setText(rig_path)
        self._update_mx5_button_enabled()

        name = Path(rig_path).stem
        chain = []
        if spec_path and Path(spec_path).exists():
            try:
                spec = json.loads(Path(spec_path).read_text())
                name = spec.get("meta", {}).get("name") or name
                chain = spec.get("chain", [])
            except (json.JSONDecodeError, OSError):
                pass

        self._name_label.setText(name)

        self._chain_list.clear()
        for i, entry in enumerate(chain, start=1):
            label = entry.get("display_name") or entry.get("kind", "?")
            kind = entry.get("kind", "")
            item = QListWidgetItem(f"{i}. {label}    [{kind}]")
            self._chain_list.addItem(item)
        self._chain_label.setVisible(bool(chain))
        self._chain_list.setVisible(bool(chain))

    def _open_folder(self) -> None:
        if self._rig_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._rig_path).parent)))

    def _copy_path(self) -> None:
        if self._rig_path:
            QGuiApplication.clipboard().setText(self._rig_path)

    def _update_mx5_button_enabled(self) -> None:
        drive = self._device_watcher.drive if self._device_watcher is not None else None
        self._mx5_button.setEnabled(drive is not None and self._rig_path is not None)

    def _on_device_changed(self, drive: Optional[Path]) -> None:
        self._update_mx5_button_enabled()
        if drive:
            self._mx5_button.setToolTip(f"Copy this rig to {drive / 'Rigs'}")
        else:
            self._mx5_button.setToolTip("Connect the MX5 (USB Transfer mode) to enable")

    def _send_to_mx5(self) -> None:
        drive = self._device_watcher.drive if self._device_watcher is not None else None
        if not self._rig_path or drive is None:
            return

        dest = drive / "Rigs" / Path(self._rig_path).name
        if dest.exists():
            reply = QMessageBox.question(
                self,
                "Overwrite existing rig?",
                f"{dest.name} already exists on the MX5. Overwrite it?",
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        try:
            shutil.copy2(self._rig_path, dest)
        except OSError as exc:
            QMessageBox.warning(self, "Copy failed", f"Could not copy rig to MX5:\n{exc}")
            return

        QMessageBox.information(self, "Sent to MX5", f"Copied to {dest}")
