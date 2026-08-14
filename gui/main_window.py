from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from gui.generate_tab import GenerateTab
from gui.history_tab import HistoryTab
from gui.settings_store import SettingsStore
from gui.settings_tab import SettingsTab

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

        header = QWidget()
        header_layout = QHBoxLayout(header)
        title = QLabel("MX5 Rig Generator")
        title.setStyleSheet("font-size: 14pt; font-weight: 700;")
        subtitle = QLabel("Prompt-to-rig for the HeadRush MX5")
        subtitle.setStyleSheet("color: #9aa0a6;")
        title_col = QVBoxLayout()
        title_col.addWidget(title)
        title_col.addWidget(subtitle)

        mx5_badge = QLabel("MX5: Not Connected")
        mx5_badge.setStyleSheet(
            "background-color: #35363a; color: #9aa0a6; padding: 4px 10px; border-radius: 10px;"
        )
        mx5_badge.setToolTip("Hardware connection detection is planned but not implemented yet")

        header_layout.addLayout(title_col)
        header_layout.addStretch(1)
        header_layout.addWidget(mx5_badge)

        self._history_tab = HistoryTab(settings)
        tabs = QTabWidget()
        tabs.addTab(GenerateTab(settings), "Generate")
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
