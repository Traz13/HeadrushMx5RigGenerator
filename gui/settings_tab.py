from typing import Optional

from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import rig_builder
from gui.cache_worker import CacheBuildWorker
from gui.settings_store import REPO_ROOT, SettingsStore

CACHE_OK_STYLE = "color: #6fcf97;"
CACHE_STALE_STYLE = "color: #e0645a;"
CACHE_MISSING_STYLE = "color: #d18b3a;"
CACHE_BUSY_STYLE = "color: #9aa0a6;"


class SettingsTab(QWidget):
    def __init__(self, settings: SettingsStore, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._settings = settings
        self._blocks_dir = str(REPO_ROOT / "Blocks")
        self._cache_worker: Optional[CacheBuildWorker] = None

        self._rig_dir_edit = QLineEdit(settings.rig_dir)
        self._rig_dir_edit.editingFinished.connect(self._on_rig_dir_edited)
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

        self._cache_status_label = QLabel("Checking template cache ...")
        self._cache_status_label.setWordWrap(True)
        self._cache_button = QPushButton("Build Cache")
        self._cache_button.clicked.connect(self._on_cache_button_clicked)
        cache_status_row = QHBoxLayout()
        cache_status_row.addWidget(self._cache_status_label, 1)
        cache_status_row.addWidget(self._cache_button)

        cache_note = QLabel(
            "Every generation scans all donor rigs + block dumps to build the "
            "structural template registry. Caching that scan to disk skips it "
            "on future runs, until Rigs/ or Blocks/ actually change."
        )
        cache_note.setWordWrap(True)
        cache_note.setStyleSheet("color: #9aa0a6; font-size: 9pt;")

        cache_box = QGroupBox("Template Cache")
        cache_box_layout = QVBoxLayout(cache_box)
        cache_box_layout.addLayout(cache_status_row)
        cache_box_layout.addWidget(cache_note)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(cache_box)
        layout.addWidget(note)
        layout.addStretch(1)

        self._refresh_cache_status()

    def _browse(self, target: QLineEdit, key: str) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select directory", target.text())
        if chosen:
            target.setText(chosen)
            setattr(self._settings, key, chosen)
            if key == "rig_dir":
                self._refresh_cache_status()

    def _on_rig_dir_edited(self) -> None:
        self._settings.rig_dir = self._rig_dir_edit.text()
        self._refresh_cache_status()

    # ------------------------------------------------------------------
    # Template cache status / (re)build
    # ------------------------------------------------------------------

    def _refresh_cache_status(self) -> None:
        try:
            status = rig_builder.get_registry_cache_status(
                rig_dir=self._rig_dir_edit.text(),
                blocks_dir=self._blocks_dir,
            )
        except Exception as e:
            self._cache_status_label.setText(f"Cache status unavailable: {e}")
            self._cache_status_label.setStyleSheet(CACHE_STALE_STYLE)
            self._cache_button.setText("Build Cache")
            return

        if not status["exists"]:
            self._cache_status_label.setText(
                "Not cached yet - the next generation will scan Rigs/ and Blocks/ from scratch."
            )
            self._cache_status_label.setStyleSheet(CACHE_MISSING_STYLE)
            self._cache_button.setText("Build Cache")
        elif status["fresh"]:
            built_at = self._format_timestamp(status["built_at"])
            self._cache_status_label.setText(
                f"Cached - {status['template_count']} block templates, built {built_at}."
            )
            self._cache_status_label.setStyleSheet(CACHE_OK_STYLE)
            self._cache_button.setText("Rebuild Cache")
        else:
            self._cache_status_label.setText(
                "Cache is stale - Rigs/ or Blocks/ changed since it was built. "
                "The next generation will rebuild it automatically."
            )
            self._cache_status_label.setStyleSheet(CACHE_STALE_STYLE)
            self._cache_button.setText("Rebuild Cache")

    @staticmethod
    def _format_timestamp(value: Optional[str]) -> str:
        if not value:
            return "unknown time"
        return value.replace("T", " ").split("+")[0]

    def _on_cache_button_clicked(self) -> None:
        if self._cache_worker is not None:
            return

        self._cache_button.setEnabled(False)
        self._cache_status_label.setText("Scanning Rigs/ and Blocks/ ...")
        self._cache_status_label.setStyleSheet(CACHE_BUSY_STYLE)

        worker = CacheBuildWorker(self._rig_dir_edit.text(), self._blocks_dir, self)
        worker.finished_ok.connect(self._on_cache_build_finished)
        worker.failed.connect(self._on_cache_build_failed)
        self._cache_worker = worker
        worker.start()

    def _on_cache_build_finished(self, status: dict) -> None:
        self._cache_worker = None
        self._cache_button.setEnabled(True)
        self._refresh_cache_status()

    def _on_cache_build_failed(self, message: str) -> None:
        self._cache_worker = None
        self._cache_button.setEnabled(True)
        self._cache_status_label.setText(f"Cache build failed: {message}")
        self._cache_status_label.setStyleSheet(CACHE_STALE_STYLE)
        self._cache_button.setText("Build Cache")
