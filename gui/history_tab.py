from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui.mx5_device import Mx5DeviceWatcher
from gui.result_panel import ResultPanel
from gui.settings_store import SettingsStore


class HistoryTab(QWidget):
    def __init__(
        self,
        settings: SettingsStore,
        device_watcher: Optional[Mx5DeviceWatcher] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._settings = settings

        self._list = QListWidget()
        self._list.currentItemChanged.connect(self._on_selection)

        refresh_button = QPushButton("Refresh")
        refresh_button.clicked.connect(self.refresh)

        self._count_label = QLabel()

        top_row = QHBoxLayout()
        top_row.addWidget(self._count_label)
        top_row.addStretch(1)
        top_row.addWidget(refresh_button)

        self._result_panel = ResultPanel(device_watcher)
        self._result_panel.setVisible(False)

        layout = QVBoxLayout(self)
        layout.addLayout(top_row)
        layout.addWidget(self._list)
        layout.addWidget(self._result_panel)

        self.refresh()

    def refresh(self) -> None:
        self._list.clear()
        self._result_panel.setVisible(False)

        output_dir = Path(self._settings.output_dir)
        pairs = []
        if output_dir.is_dir():
            for rig_file in output_dir.glob("*.rig"):
                spec_file = rig_file.parent / f"{rig_file.stem}.spec.json"
                pairs.append((rig_file, spec_file if spec_file.exists() else None))
        pairs.sort(key=lambda p: p[0].stat().st_mtime, reverse=True)

        self._count_label.setText(f"{len(pairs)} rig(s) in your output folder")
        if not pairs:
            self._count_label.setText("No rigs generated yet - try the Generate tab.")

        for rig_file, spec_file in pairs:
            item = QListWidgetItem(rig_file.stem.replace("_", " "))
            item.setData(
                Qt.ItemDataRole.UserRole, (str(rig_file), str(spec_file) if spec_file else None)
            )
            self._list.addItem(item)

    def _on_selection(self, current: Optional[QListWidgetItem], _previous: Optional[QListWidgetItem]) -> None:
        if current is None:
            self._result_panel.setVisible(False)
            return
        rig_path, spec_path = current.data(Qt.ItemDataRole.UserRole)
        self._result_panel.set_result(rig_path, spec_path)
        self._result_panel.setVisible(True)
