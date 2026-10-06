"""Background workers. All GUI updates happen through queued Signal delivery.

The workers never touch widgets; results and agent events are plain dicts.
"""
from PySide6.QtCore import QThread, Signal

from ..core.runner import run_antenna


class AgentWorker(QThread):
    """One full DesignSession (LLM + FDTD iterations) off the GUI thread."""

    event = Signal(dict)
    done = Signal(dict)

    def __init__(self, prompt, model, iters, fast_mode, parent=None):
        super().__init__(parent)
        self.prompt, self.model, self.iters, self.fast_mode = prompt, model, iters, fast_mode
        self._cancel = False

    def cancel(self):
        """Cooperative stop: takes effect between iterations, never mid-FDTD."""
        self._cancel = True

    def run(self):
        from ..agent.session import DesignSession

        session = DesignSession(model=self.model, max_iterations=self.iters,
                                fast_mode=self.fast_mode,
                                on_event=lambda e: self.event.emit(e),
                                should_cancel=lambda: self._cancel)
        try:
            result = session.run(self.prompt)
        except Exception as exc:  # never kill the GUI thread silently
            result = {"ok": False, "reason": f"worker_error: {exc}"}
        self.done.emit(result)


class RunWorker(QThread):
    """One direct simulation through the validated core facade."""

    done = Signal(dict)

    def __init__(self, atype, params, fast_mode, parent=None):
        super().__init__(parent)
        self.atype, self.params, self.fast_mode = atype, params, fast_mode

    def run(self):
        # A single FDTD solve cannot be interrupted safely mid-run; it always
        # runs to completion and publishes (or errors) before this returns.
        self.done.emit(run_antenna(self.atype, self.params, fast_mode=self.fast_mode))
