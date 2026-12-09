"""
Editor for a lane's list of road marks.

A list shows one row per mark (s-offset and a summary); the form below edits the
selected mark. The first mark always starts at s = 0 and cannot be removed.
"""

from copy import deepcopy
from dataclasses import replace
from typing import Callable, List, Optional, Tuple

from PyQt6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from orbit_core.models import RoadMark, RoadMarkType
from orbit_core.utils import format_enum_name

from ..utils import set_combo_by_data

MARK_COLORS = ["white", "yellow", "blue", "green", "red", "orange", "standard"]
MARK_WEIGHTS = ["standard", "bold"]
LANE_CHANGES = [(None, "Default"), ("both", "Both"), ("increase", "Increase"),
                ("decrease", "Decrease"), ("none", "None")]
#: Maps a mark type to its default (dash length, gap) in metres, or None if dashes don't apply.
DashDefaults = Callable[[RoadMarkType], Optional[Tuple[float, float]]]
#: Where a new mark starts after the selected one when the user clicks Add.
NEW_MARK_STEP_M = 10.0


class RoadMarksEditor(QWidget):
    """Edit a list of RoadMark; marks() returns them sorted by s-offset."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._marks: List[RoadMark] = [RoadMark()]
        self._loading = False
        self._dash_defaults: Optional[DashDefaults] = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._create_list())
        layout.addLayout(self._create_columns())
        self._refresh_list(select=0)

    def set_marks(self, marks: List[RoadMark]) -> None:
        """Load copies of marks for editing."""
        self._marks = sorted((deepcopy(m) for m in marks), key=lambda m: m.s_offset) or [RoadMark()]
        self._refresh_list(select=0)

    def set_dash_defaults(self, provider: Optional[DashDefaults]) -> None:
        """Provider of (length, gap) for a mark type, used to fill empty dash fields on type change."""
        self._dash_defaults = provider

    def marks(self) -> List[RoadMark]:
        """The edited marks, sorted, with the first at s = 0."""
        ordered = sorted(self._marks, key=lambda m: m.s_offset)
        ordered[0] = replace(ordered[0], s_offset=0.0)
        return [deepcopy(m) for m in ordered]

    def _create_list(self) -> QHBoxLayout:
        """Mark list with Add/Remove buttons."""
        row = QHBoxLayout()
        self.mark_list = QListWidget()
        self.mark_list.setMaximumHeight(90)
        self.mark_list.setToolTip("Marks along the lane, from the lane section start. "
                                  "Each mark applies until the next one.")
        self.mark_list.currentRowChanged.connect(self._load_selected)
        row.addWidget(self.mark_list)
        buttons = QVBoxLayout()
        self.add_button = QPushButton("Add")
        self.add_button.setToolTip("Add a mark after the selected one (e.g. where solid turns broken)")
        self.add_button.clicked.connect(self._add_mark)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self._remove_mark)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        buttons.addStretch()
        row.addLayout(buttons)
        return row

    def _create_columns(self) -> QHBoxLayout:
        """Fields for the selected mark in two columns: appearance left, geometry and lane change right."""
        left, right = QFormLayout(), QFormLayout()
        self._create_fields(left, right)
        columns = QHBoxLayout()
        columns.addLayout(left)
        columns.addLayout(right)
        return columns

    def _create_fields(self, left: QFormLayout, right: QFormLayout) -> None:
        """Create the mark fields and connect their change signals."""
        self.s_offset_spin = self._spin(0.0, 100000.0, 1.0, "Start of this mark from the lane section start")
        left.addRow("Starts at:", self.s_offset_spin)
        self.type_combo = QComboBox()
        for mark_type in RoadMarkType:
            self.type_combo.addItem(format_enum_name(mark_type), mark_type)
        left.addRow("Type:", self.type_combo)
        self.color_combo = self._combo([(c, c.capitalize()) for c in MARK_COLORS],
                                       "Color of the road marking (e.g. yellow for centre lines)")
        left.addRow("Color:", self.color_combo)
        self.weight_combo = self._combo([(w, w.capitalize()) for w in MARK_WEIGHTS],
                                        "Line weight (bold for edge lines)")
        left.addRow("Weight:", self.weight_combo)
        self.width_spin = self._spin(0.05, 0.50, 0.01, "Width of the painted marking")
        right.addRow("Width:", self.width_spin)
        self.dash_length_spin = self._dash_spin("Visible dash length of broken marks")
        right.addRow("Dash Length:", self.dash_length_spin)
        self.dash_gap_spin = self._dash_spin("Gap between dashes of broken marks")
        right.addRow("Dash Gap:", self.dash_gap_spin)
        self.lane_change_combo = self._combo(LANE_CHANGES, "Lane changes allowed across this mark; "
                                             "Default is both for lanes and none for the centre lane")
        right.addRow("Lane Change:", self.lane_change_combo)
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        for combo in (self.color_combo, self.weight_combo, self.lane_change_combo):
            combo.currentIndexChanged.connect(self._store_selected)
        for spin in (self.s_offset_spin, self.width_spin, self.dash_length_spin, self.dash_gap_spin):
            spin.valueChanged.connect(self._store_selected)

    @staticmethod
    def _combo(items, tooltip: str) -> QComboBox:
        """Combo of (data, label) items."""
        combo = QComboBox()
        for data, label in items:
            combo.addItem(label, data)
        combo.setToolTip(tooltip)
        return combo

    @staticmethod
    def _spin(low: float, high: float, step: float, tooltip: str) -> QDoubleSpinBox:
        """Metre spin box."""
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setDecimals(2)
        spin.setSuffix(" m")
        spin.setToolTip(tooltip)
        return spin

    def _dash_spin(self, tooltip: str) -> QDoubleSpinBox:
        """Spin box where 0 shows as Default; length and gap are only exported together."""
        spin = self._spin(0.0, 50.0, 0.5, f"{tooltip}. Set both length and gap to export them; "
                                          "Default leaves it to the simulator.")
        spin.setSpecialValueText("Default")
        return spin

    def _refresh_list(self, select: int, reload_form: bool = True) -> None:
        """Rebuild list rows from the marks, keeping them sorted.

        reload_form=False keeps the form as typed (e.g. a dash length entered before its gap).
        """
        self._marks.sort(key=lambda m: m.s_offset)
        self.mark_list.blockSignals(True)
        self.mark_list.clear()
        for mark in self._marks:
            dash = f", {mark.line_length:g}+{mark.line_space:g} m" if mark.line_length and mark.line_space else ""
            self.mark_list.addItem(f"{mark.s_offset:g} m: {format_enum_name(mark.mark_type)}, {mark.color}{dash}")
        self.mark_list.setCurrentRow(min(select, len(self._marks) - 1))
        self.mark_list.blockSignals(False)
        if reload_form:
            self._load_selected(self.mark_list.currentRow())
        else:
            self.remove_button.setEnabled(self.mark_list.currentRow() > 0)

    def _load_selected(self, row: int) -> None:
        """Show the selected mark in the form."""
        if row < 0:
            return
        mark = self._marks[row]
        self._loading = True
        self.s_offset_spin.setValue(mark.s_offset)
        self.s_offset_spin.setEnabled(row > 0)
        set_combo_by_data(self.type_combo, mark.mark_type)
        set_combo_by_data(self.color_combo, mark.color)
        set_combo_by_data(self.weight_combo, mark.weight)
        set_combo_by_data(self.lane_change_combo, mark.lane_change)
        self.width_spin.setValue(mark.width)
        self.dash_length_spin.setValue(mark.line_length or 0.0)
        self.dash_gap_spin.setValue(mark.line_space or 0.0)
        self._loading = False
        self.remove_button.setEnabled(row > 0)

    def _on_type_changed(self) -> None:
        """Fill empty dash fields from the country defaults, then store."""
        if not self._loading and self._dash_defaults is not None and not (
                self.dash_length_spin.value() or self.dash_gap_spin.value()):
            defaults = self._dash_defaults(self.type_combo.currentData())
            if defaults:
                self._loading = True
                self.dash_length_spin.setValue(defaults[0])
                self.dash_gap_spin.setValue(defaults[1])
                self._loading = False
        self._store_selected()

    def _store_selected(self) -> None:
        """Write the form back into the selected mark."""
        row = self.mark_list.currentRow()
        if self._loading or row < 0:
            return
        length, gap = self.dash_length_spin.value(), self.dash_gap_spin.value()
        both_set = length > 0 and gap > 0
        mark = replace(
            self._marks[row],
            s_offset=self.s_offset_spin.value() if row > 0 else 0.0,
            mark_type=self.type_combo.currentData(),
            color=self.color_combo.currentData(),
            weight=self.weight_combo.currentData(),
            width=self.width_spin.value(),
            lane_change=self.lane_change_combo.currentData(),
            line_length=length if both_set else None,
            line_space=gap if both_set else None,
        )
        self._marks[row] = mark
        self._refresh_list(select=self._row_of(mark), reload_form=False)

    def _row_of(self, mark: RoadMark) -> int:
        """Row of mark after sorting, matched by identity (equal marks may exist)."""
        self._marks.sort(key=lambda m: m.s_offset)
        return next(i for i, m in enumerate(self._marks) if m is mark)

    def _add_mark(self) -> None:
        """Copy the selected mark a step further along the lane."""
        row = max(self.mark_list.currentRow(), 0)
        new_mark = replace(self._marks[row], s_offset=self._marks[row].s_offset + NEW_MARK_STEP_M)
        self._marks.append(new_mark)
        self._refresh_list(select=self._row_of(new_mark))

    def _remove_mark(self) -> None:
        """Remove the selected mark (never the first)."""
        row = self.mark_list.currentRow()
        if row > 0:
            del self._marks[row]
            self._refresh_list(select=row - 1)
