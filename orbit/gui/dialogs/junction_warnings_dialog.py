"""Non-modal list of junction warnings with a button to open each junction."""

from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialogButtonBox, QGridLayout, QLabel, QPushButton, QWidget

from orbit_core.export.junction_validator import validate_junctions_by_id
from orbit_core.models import Project

from .base_dialog import BaseDialog


class JunctionWarningsDialog(BaseDialog):
    """Junction warnings grouped per junction; Show opens it and re-checks afterwards."""

    def __init__(self, project: Project, show_junction: Callable[[str], None], parent=None):
        super().__init__("Junction Warnings", parent, min_width=600, min_height=300, scrollable=True)
        self.project = project
        self._show_junction = show_junction
        self.setModal(False)
        self.setup_ui()
        self.load_properties()

    def setup_ui(self):
        """Setup the dialog UI."""
        self._summary_label = QLabel()
        self.get_main_layout().addWidget(self._summary_label)
        self._list_widget = QWidget()
        self._grid = QGridLayout(self._list_widget)
        self._grid.setColumnStretch(1, 1)
        self.get_main_layout().addWidget(self._list_widget)
        self.get_main_layout().addStretch()
        self.create_button_box(QDialogButtonBox.StandardButton.Close)

    def load_properties(self):
        """Re-run the junction check and rebuild the list."""
        while self._grid.count():
            self._grid.takeAt(0).widget().deleteLater()
        by_id = validate_junctions_by_id(self.project)
        self._summary_label.setText(
            f"{len(by_id)} junction(s) with inconsistent connections:" if by_id
            else "All junction connections are consistent."
        )
        for row, (junction_id, warnings) in enumerate(by_id.items()):
            show_btn = QPushButton("Show")
            show_btn.clicked.connect(lambda _, jid=junction_id: self._on_show(jid))
            self._grid.addWidget(show_btn, row, 0, Qt.AlignmentFlag.AlignTop)
            label = QLabel("\n".join(warnings))
            label.setWordWrap(True)
            self._grid.addWidget(label, row, 1)

    def _on_show(self, junction_id: str):
        """Open the junction, then refresh to reflect any fixes."""
        self._show_junction(junction_id)
        self.load_properties()
