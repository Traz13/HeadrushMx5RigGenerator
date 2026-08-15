import re
from typing import Optional

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui.bridge import RigGenerationWorker
from gui.mx5_device import Mx5DeviceWatcher
from gui.result_panel import ResultPanel
from gui.settings_store import SettingsStore

STAGE_RE = re.compile(r"^\[(\d)/5]")
STAGE_LABELS = [
    "Initialize agent",
    "Prepare template registry",
    "Plan chain (pass 1/2)",
    "Fill parameters (pass 2/2)",
    "Compile rig",
]
MODEL_OPTIONS = ["gpt-5-mini", "gpt-5"]


class GenerateTab(QWidget):
    def __init__(
        self,
        settings: SettingsStore,
        device_watcher: Optional[Mx5DeviceWatcher] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._settings = settings
        self._worker = RigGenerationWorker(self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)
        self._current_stage = 0

        self._prompt_edit = QPlainTextEdit()
        self._prompt_edit.setPlaceholderText(
            'e.g. "warm clean tone with a slapback delay and a bit of spring reverb"'
        )
        self._prompt_edit.setFixedHeight(90)

        self._model_note = QLabel(
            "Amp/cab models are preferred from real device data when available; a few "
            "documented-only models may occasionally be used if nothing verified fits. "
            "IR blocks are never assigned a specific IR - load one manually on the "
            "device after transferring the rig."
        )
        self._model_note.setWordWrap(True)
        self._model_note.setStyleSheet("color: #9aa0a6; font-size: 9pt;")

        self._advanced_toggle = QPushButton("Show advanced options")
        self._advanced_toggle.setCheckable(True)
        self._advanced_toggle.toggled.connect(self._toggle_advanced)

        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)
        self._model_combo.addItems(MODEL_OPTIONS)
        self._model_combo.setCurrentText(settings.model)

        self._rig_dir_edit = QLineEdit(settings.rig_dir)
        rig_dir_browse = QPushButton("Browse...")
        rig_dir_browse.clicked.connect(lambda: self._browse(self._rig_dir_edit))

        self._output_dir_edit = QLineEdit(settings.output_dir)
        output_dir_browse = QPushButton("Browse...")
        output_dir_browse.clicked.connect(lambda: self._browse(self._output_dir_edit))

        rig_dir_row = QHBoxLayout()
        rig_dir_row.addWidget(self._rig_dir_edit)
        rig_dir_row.addWidget(rig_dir_browse)
        output_dir_row = QHBoxLayout()
        output_dir_row.addWidget(self._output_dir_edit)
        output_dir_row.addWidget(output_dir_browse)

        self._advanced_widget = QWidget()
        advanced_form = QFormLayout(self._advanced_widget)
        advanced_form.addRow("Model", self._model_combo)
        advanced_form.addRow("Rig template directory", rig_dir_row)
        advanced_form.addRow("Output directory", output_dir_row)
        self._advanced_widget.setVisible(False)

        self._generate_button = QPushButton("Generate")
        self._generate_button.clicked.connect(self._start_generate)
        self._cancel_button = QPushButton("Cancel")
        self._cancel_button.clicked.connect(self._worker.cancel)
        self._cancel_button.setVisible(False)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(self._cancel_button)
        button_row.addWidget(self._generate_button)

        prompt_group = QGroupBox("Generate a rig")
        prompt_layout = QVBoxLayout(prompt_group)
        prompt_layout.addWidget(self._prompt_edit)
        prompt_layout.addWidget(self._model_note)
        prompt_layout.addWidget(self._advanced_toggle)
        prompt_layout.addWidget(self._advanced_widget)
        prompt_layout.addLayout(button_row)

        self._progress_group = QGroupBox("Progress")
        self._status_label = QLabel("Idle")
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 5)
        self._progress_bar.setTextVisible(False)

        self._stage_labels = [QLabel(text) for text in STAGE_LABELS]
        stage_row = QHBoxLayout()
        for lbl in self._stage_labels:
            lbl.setStyleSheet("padding: 4px; border: 1px solid #444; border-radius: 4px;")
            lbl.setWordWrap(True)
            stage_row.addWidget(lbl)

        self._log_toggle = QPushButton("Show raw log")
        self._log_toggle.setCheckable(True)
        self._log_toggle.toggled.connect(self._toggle_log)
        self._log_view = QPlainTextEdit()
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumHeight(200)
        self._log_view.setVisible(False)

        progress_layout = QVBoxLayout(self._progress_group)
        progress_layout.addWidget(self._status_label)
        progress_layout.addWidget(self._progress_bar)
        progress_layout.addLayout(stage_row)
        progress_layout.addWidget(self._log_toggle)
        progress_layout.addWidget(self._log_view)
        self._progress_group.setVisible(False)

        self._error_label = QLabel()
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet("color: #e05555;")
        self._error_label.setVisible(False)

        self._result_panel = ResultPanel(device_watcher)
        self._result_panel.setVisible(False)

        layout = QVBoxLayout(self)
        layout.addWidget(prompt_group)
        layout.addWidget(self._progress_group)
        layout.addWidget(self._error_label)
        layout.addWidget(self._result_panel)
        layout.addStretch(1)

    def _browse(self, target: QLineEdit) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select directory", target.text())
        if chosen:
            target.setText(chosen)

    def _toggle_advanced(self, checked: bool) -> None:
        self._advanced_widget.setVisible(checked)
        self._advanced_toggle.setText("Hide advanced options" if checked else "Show advanced options")

    def _toggle_log(self, checked: bool) -> None:
        self._log_view.setVisible(checked)
        self._log_toggle.setText("Hide raw log" if checked else "Show raw log")

    def _start_generate(self) -> None:
        prompt = self._prompt_edit.toPlainText().strip()
        if not prompt or self._worker.is_running():
            return

        self._settings.model = self._model_combo.currentText()
        self._settings.rig_dir = self._rig_dir_edit.text()
        self._settings.output_dir = self._output_dir_edit.text()

        self._current_stage = 0
        self._log_view.clear()
        self._error_label.setVisible(False)
        self._result_panel.setVisible(False)
        self._progress_group.setVisible(True)
        self._status_label.setText("Generating...")
        self._update_stages()

        self._generate_button.setEnabled(False)
        self._prompt_edit.setEnabled(False)
        self._cancel_button.setVisible(True)

        self._worker.start(
            prompt,
            self._settings.rig_dir,
            self._settings.output_dir,
            self._settings.model,
        )

    def _on_progress(self, line: str) -> None:
        self._log_view.appendPlainText(line)
        match = STAGE_RE.match(line)
        if match:
            self._current_stage = max(self._current_stage, int(match.group(1)))
            self._update_stages()

    def _update_stages(self) -> None:
        self._progress_bar.setValue(self._current_stage)
        for i, lbl in enumerate(self._stage_labels, start=1):
            if i <= self._current_stage:
                lbl.setStyleSheet(
                    "padding: 4px; border: 1px solid #4c8bf5; border-radius: 4px;"
                    " background-color: rgba(76, 139, 245, 0.15);"
                )
            else:
                lbl.setStyleSheet("padding: 4px; border: 1px solid #444; border-radius: 4px;")

    def _reset_run_state(self) -> None:
        self._generate_button.setEnabled(True)
        self._prompt_edit.setEnabled(True)
        self._cancel_button.setVisible(False)

    def _on_finished(self, result: dict) -> None:
        self._reset_run_state()
        self._current_stage = 5
        self._update_stages()
        self._status_label.setText("Done")
        self._result_panel.set_result(result["rig_path"], result.get("spec_path"))
        self._result_panel.setVisible(True)

    def _on_failed(self, message: str, error_type: str) -> None:
        self._reset_run_state()
        self._status_label.setText("Failed")
        self._error_label.setText(f"{error_type}: {message}")
        self._error_label.setVisible(True)

    def _on_cancelled(self) -> None:
        self._reset_run_state()
        self._status_label.setText("Cancelled")
