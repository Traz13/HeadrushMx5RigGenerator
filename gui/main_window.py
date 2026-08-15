from typing import Optional

from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from gui.generate_tab import GenerateTab
from gui.history_tab import HistoryTab
from gui.mx5_device import Mx5DeviceWatcher
from gui.settings_store import SettingsStore
from gui.settings_tab import SettingsTab

BADGE_DISCONNECTED_STYLE = (
    "background-color: #35363a; color: #9aa0a6; padding: 4px 10px; border-radius: 10px;"
)
BADGE_CONNECTED_STYLE = (
    "background-color: #1f3d2b; color: #6fcf97; padding: 4px 10px; border-radius: 10px;"
)

STYLE_SHEET = """
QMainWindow, QWidget { background-color: #1e1f22; color: #e6e6e6; }
QGroupBox { border: 1px solid #3a3b3e; border-radius: 6px; margin-top: 10px; padding-top: 10px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
QPushButton { background-color: #2c2d30; border: 1px solid #444; border-radius: 4px; padding: 6px 12px; }
QPushButton:hover { background-color: #35363a; }
QPushButton:disabled { color: #777; }
QLineEdit, QComboBox, QPlainTextEdit, QListWidget {
    background-color: #26272b; border: 1px solid #3a3b3e; border-radius: 4px; padding: 4px;
}
QTabWidget::pane { border: none; }
QTabBar::tab { background: #26272b; padding: 6px 14px; margin-right: 2px; border-top-left-radius: 4px; border-top-right-radius: 4px; }
QTabBar::tab:selected { background: #35363a; }
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MX5 Rig Generator")
        self.resize(760, 720)
        self.setStyleSheet(STYLE_SHEET)

        settings = SettingsStore()
        self._device_watcher = Mx5DeviceWatcher(self)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        title = QLabel("MX5 Rig Generator")
        title.setStyleSheet("font-size: 14pt; font-weight: 700;")
        subtitle = QLabel("Prompt-to-rig for the HeadRush MX5")
        subtitle.setStyleSheet("color: #9aa0a6;")
        title_col = QVBoxLayout()
        title_col.addWidget(title)
        title_col.addWidget(subtitle)

        self._mx5_badge = QLabel("MX5: Not Connected")
        self._mx5_badge.setStyleSheet(BADGE_DISCONNECTED_STYLE)
        self._mx5_badge.setToolTip("Plug in the MX5 and set it to USB Transfer mode")
        self._device_watcher.changed.connect(self._on_device_changed)
        self._on_device_changed(self._device_watcher.drive)

        header_layout.addLayout(title_col)
        header_layout.addStretch(1)
        header_layout.addWidget(self._mx5_badge)

        self._history_tab = HistoryTab(settings, self._device_watcher)
        tabs = QTabWidget()
        tabs.addTab(GenerateTab(settings, self._device_watcher), "Generate")
        tabs.addTab(self._history_tab, "History")
        tabs.addTab(SettingsTab(settings), "Settings")
        tabs.currentChanged.connect(self._on_tab_changed)
        self._tabs = tabs

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(header)
        layout.addWidget(tabs)
        self.setCentralWidget(central)

    def _on_tab_changed(self, index: int) -> None:
        if self._tabs.widget(index) is self._history_tab:
            self._history_tab.refresh()

    def _on_device_changed(self, drive: Optional[object]) -> None:
        if drive:
            self._mx5_badge.setText(f"MX5: Connected ({drive})")
            self._mx5_badge.setStyleSheet(BADGE_CONNECTED_STYLE)
            self._mx5_badge.setToolTip(str(drive))
        else:
            self._mx5_badge.setText("MX5: Not Connected")
            self._mx5_badge.setStyleSheet(BADGE_DISCONNECTED_STYLE)
            self._mx5_badge.setToolTip("Plug in the MX5 and set it to USB Transfer mode")
