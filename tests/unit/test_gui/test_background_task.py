"""Tests for run_in_background: result/exception hand-off and a responsive GUI thread."""

import threading
import time

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from orbit.gui.utils.background_task import run_in_background

_app = QApplication.instance() or QApplication([])


def test_returns_result_from_worker_thread():
    thread_ids = []

    def work(a, b):
        thread_ids.append(threading.get_ident())
        return a + b

    assert run_in_background(work, 2, 3) == 5
    assert thread_ids[0] != threading.get_ident()


def test_reraises_worker_exception():
    def fail():
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        run_in_background(fail)


def test_gui_events_processed_while_waiting():
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(10)
    try:
        run_in_background(time.sleep, 0.3)
    finally:
        timer.stop()
    assert len(ticks) >= 5
