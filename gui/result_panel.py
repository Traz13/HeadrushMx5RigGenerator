"""Shows a generated rig: name, path, quick actions, and its signal chain.
Reused by both the Generate tab (right after a run) and the History tab
(when an existing rig is selected).
"""

import json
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
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class ResultPanel(QGroupBox):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__("Result", parent)

        self._rig_path: Optional[str] = None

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
        self._mx5_button.setToolTip("Coming soon - auto-copy to a connected MX5")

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
