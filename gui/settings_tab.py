from typing import Optional

from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui.settings_store import SettingsStore


class SettingsTab(QWidget):
    def __init__(self, settings: SettingsStore, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._settings = settings

        self._rig_dir_edit = QLineEdit(settings.rig_dir)
        self._rig_dir_edit.editingFinished.connect(
            lambda: setattr(self._settings, "rig_dir", self._rig_dir_edit.text())
        )
        rig_dir_browse = QPushButton("Browse...")
        rig_dir_browse.clicked.connect(lambda: self._browse(self._rig_dir_edit, "rig_dir"))
        rig_dir_row = QHBoxLayout()
        rig_dir_row.addWidget(self._rig_dir_edit)
        rig_dir_row.addWidget(rig_dir_browse)

        self._output_dir_edit = QLineEdit(settings.output_dir)
        self._output_dir_edit.editingFinished.connect(
            lambda: setattr(self._settings, "output_dir", self._output_dir_edit.text())
        )
        output_dir_browse = QPushButton("Browse...")
        output_dir_browse.clicked.connect(lambda: self._browse(self._output_dir_edit, "output_dir"))
        output_dir_row = QHBoxLayout()
        output_dir_row.addWidget(self._output_dir_edit)
        output_dir_row.addWidget(output_dir_browse)

        self._model_edit = QLineEdit(settings.model)
        self._model_edit.editingFinished.connect(
            lambda: setattr(self._settings, "model", self._model_edit.text())
        )

        note = QLabel(
            "Generation runs with the same Python interpreter running this app, "
            "so it already has the dependencies it needs."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #9aa0a6; font-size: 9pt;")

        form = QFormLayout()
        form.addRow("Rig template directory", rig_dir_row)
        form.addRow("Output directory", output_dir_row)
        form.addRow("Default model", self._model_edit)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addStretch(1)

    def _browse(self, target: QLineEdit, key: str) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select directory", target.text())
        if chosen:
            target.setText(chosen)
            setattr(self._settings, key, chosen)
