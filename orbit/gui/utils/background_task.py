"""Run slow, blocking work (e.g. network requests) off the GUI thread."""

from typing import Any, Callable

from PyQt6.QtCore import QEventLoop, QThread


class _CallThread(QThread):
    """Thread that calls func(*args) and stores its result or exception."""

    def __init__(self, func: Callable[..., Any], *args: Any):
        super().__init__()
        self._func = func
        self._args = args
        self.result: Any = None
        self.error: BaseException | None = None

    def run(self):
        try:
            self.result = self._func(*self._args)
        except BaseException as e:  # re-raised in the GUI thread by run_in_background
            self.error = e


def run_in_background(func: Callable[..., Any], *args: Any) -> Any:
    """
    Call func(*args) in a worker thread and return its result, keeping the GUI responsive meanwhile.

    func must not touch Qt widgets or data the GUI reads while it runs. The caller
    should block user input (e.g. a window-modal progress dialog), since GUI events
    are processed while waiting. Exceptions from func are re-raised here.
    """
    thread = _CallThread(func, *args)
    loop = QEventLoop()
    thread.finished.connect(loop.quit)  # queued to this thread, so it cannot fire before exec()
    thread.start()
    loop.exec()
    thread.wait()
    if thread.error is not None:
        raise thread.error
    return thread.result
