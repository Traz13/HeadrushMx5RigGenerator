"""Thin wrapper over QSettings - Qt's built-in cross-platform settings
persistence (registry on Windows, plist on macOS, ini on Linux). No manual
JSON file needed.
"""

from pathlib import Path

from PySide6.QtCore import QSettings

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "rig_dir": str(REPO_ROOT / "Rigs"),
    "output_dir": str(REPO_ROOT / "OutRigs"),
    "model": "gpt-5-mini",
}


class SettingsStore:
    def __init__(self):
        self._settings = QSettings("HeadRushTools", "MX5RigGenerator")

    def get(self, key: str) -> str:
        return str(self._settings.value(key, DEFAULTS[key]))

    def set(self, key: str, value: str) -> None:
        self._settings.setValue(key, value)

    @property
    def rig_dir(self) -> str:
        return self.get("rig_dir")

    @rig_dir.setter
    def rig_dir(self, value: str) -> None:
        self.set("rig_dir", value)

    @property
    def output_dir(self) -> str:
        return self.get("output_dir")

    @output_dir.setter
    def output_dir(self, value: str) -> None:
        self.set("output_dir", value)

    @property
    def model(self) -> str:
        return self.get("model")

    @model.setter
    def model(self, value: str) -> None:
        self.set("model", value)
