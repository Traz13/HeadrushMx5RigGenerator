"""QThread wrapper around rig_builder.build_registry_cache() so rebuilding
the template registry (parsing ~270 donor rigs + ~86 block dumps) never
blocks the UI thread. Runs in-process (unlike RigGenerationWorker, which
shells out to a subprocess) since it doesn't need OpenAI/network access -
just the already-imported rig_builder module.
"""

from typing import Optional

from PySide6.QtCore import QThread, Signal

import rig_builder


class CacheBuildWorker(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, rig_dir: str, blocks_dir: str, parent: Optional[object] = None):
        super().__init__(parent)
        self._rig_dir = rig_dir
        self._blocks_dir = blocks_dir

    def run(self) -> None:
        try:
            status = rig_builder.build_registry_cache(
                rig_dir=self._rig_dir,
                blocks_dir=self._blocks_dir,
            )
        except Exception as e:
            self.failed.emit(str(e))
            return
        self.finished_ok.emit(status)
