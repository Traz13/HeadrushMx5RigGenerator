"""QProcess wrapper that spawns desktop_bridge.py and turns its stdout into
Qt signals. QProcess is async/signal-based, so this never blocks the UI
thread, and cancellation is a plain QProcess.kill() - no unsafe thread
termination involved.
"""

import json
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QProcess, Signal

RESULT_PREFIX = "RIG_RESULT_JSON:"
REPO_ROOT = Path(__file__).resolve().parent.parent


class RigGenerationWorker(QObject):
    progress = Signal(str)
    finished = Signal(dict)
    failed = Signal(str, str)  # message, error_type
    cancelled = Signal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._process: Optional[QProcess] = None
        self._result_line: Optional[str] = None
        self._stderr_buf = ""
        self._cancel_requested = False

    def is_running(self) -> bool:
        return self._process is not None

    def start(self, prompt: str, rig_dir: str, output_dir: str, model: str) -> None:
        if self.is_running():
            raise RuntimeError("A generation is already running.")

        self._result_line = None
        self._stderr_buf = ""
        self._cancel_requested = False

        process = QProcess(self)
        process.setWorkingDirectory(str(REPO_ROOT))
        process.readyReadStandardOutput.connect(self._on_stdout)
        process.readyReadStandardError.connect(self._on_stderr)
        process.finished.connect(self._on_finished)
        process.errorOccurred.connect(self._on_error)

        args = [
            str(REPO_ROOT / "desktop_bridge.py"),
            prompt,
            "--rig-dir",
            rig_dir,
            "--output-dir",
            output_dir,
            "--model",
            model,
        ]
        self._process = process
        process.start(sys.executable, args)

    def cancel(self) -> None:
        if self._process is not None:
            self._cancel_requested = True
            self._process.kill()

    def _on_stdout(self) -> None:
        if self._process is None:
            return
        data = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in data.splitlines():
            if line.startswith(RESULT_PREFIX):
                self._result_line = line[len(RESULT_PREFIX):]
            else:
                self.progress.emit(line)

    def _on_stderr(self) -> None:
        if self._process is None:
            return
        data = bytes(self._process.readAllStandardError()).decode("utf-8", errors="replace")
        self._stderr_buf += data

    def _on_error(self, error) -> None:
        if self._process is not None and self._process.state() == QProcess.ProcessState.NotRunning:
            self._process = None
            if not self._cancel_requested:
                self.failed.emit(f"Failed to launch Python process ({error}).", "SpawnError")

    def _on_finished(self, exit_code: int, exit_status) -> None:
        result_line = self._result_line
        stderr_buf = self._stderr_buf
        cancelled = self._cancel_requested
        self._process = None

        if cancelled:
            self.cancelled.emit()
            return

        if result_line:
            try:
                parsed = json.loads(result_line)
            except json.JSONDecodeError:
                parsed = None
            if parsed is not None:
                if parsed.get("ok"):
                    self.finished.emit(parsed)
                else:
                    self.failed.emit(
                        parsed.get("error", "Generation failed with no error detail."),
                        parsed.get("error_type", "UnknownError"),
                    )
                return

        if exit_code == 0:
            self.failed.emit("Process exited cleanly but produced no result.", "UnknownError")
        else:
            tail_lines = stderr_buf.strip().splitlines()[-20:]
            tail = "\n".join(tail_lines)
            self.failed.emit(tail or f"Process exited with code {exit_code}", "ProcessError")
