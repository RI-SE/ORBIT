"""Tests for the lane dialog's road marks editor."""

from PyQt6.QtWidgets import QApplication

from orbit.gui.widgets.road_marks_editor import NEW_MARK_STEP_M, RoadMarksEditor
from orbit_core.models import RoadMark, RoadMarkType

_app = QApplication.instance() or QApplication([])


def _editor(marks):
    editor = RoadMarksEditor()
    editor.set_marks(marks)
    return editor


def test_set_marks_copies_and_sorts():
    original = [RoadMark(RoadMarkType.BROKEN, s_offset=20.0), RoadMark(RoadMarkType.SOLID)]
    editor = _editor(original)
    editor.type_combo.setCurrentIndex(editor.type_combo.findData(RoadMarkType.NONE))
    assert original[1].mark_type == RoadMarkType.SOLID
    assert [m.s_offset for m in editor.marks()] == [0.0, 20.0]
    assert editor.marks()[0].mark_type == RoadMarkType.NONE


def test_add_copies_selected_mark_further_along():
    editor = _editor([RoadMark(RoadMarkType.BROKEN, color="yellow")])
    editor.add_button.click()
    marks = editor.marks()
    assert [m.s_offset for m in marks] == [0.0, NEW_MARK_STEP_M]
    assert marks[1].color == "yellow"
    assert editor.mark_list.currentRow() == 1
    assert editor.remove_button.isEnabled()


def test_first_mark_fixed_at_start_and_not_removable():
    editor = _editor([RoadMark(), RoadMark(RoadMarkType.BROKEN, s_offset=5.0)])
    editor.mark_list.setCurrentRow(0)
    assert not editor.s_offset_spin.isEnabled()
    assert not editor.remove_button.isEnabled()
    editor.mark_list.setCurrentRow(1)
    editor.remove_button.click()
    assert len(editor.marks()) == 1


def test_moving_mark_resorts_and_keeps_selection():
    editor = _editor([RoadMark(), RoadMark(RoadMarkType.BROKEN, s_offset=5.0),
                      RoadMark(RoadMarkType.NONE, s_offset=10.0)])
    editor.mark_list.setCurrentRow(1)
    editor.s_offset_spin.setValue(15.0)
    assert [m.mark_type for m in editor.marks()] == [RoadMarkType.SOLID, RoadMarkType.NONE, RoadMarkType.BROKEN]
    assert editor.mark_list.currentRow() == 2


def test_dash_needs_both_length_and_gap():
    editor = _editor([RoadMark(RoadMarkType.BROKEN)])
    editor.dash_length_spin.setValue(3.0)
    assert editor.marks()[0].line_length is None
    editor.dash_gap_spin.setValue(9.0)
    assert (editor.marks()[0].line_length, editor.marks()[0].line_space) == (3.0, 9.0)


def _defaults(mark_type):
    return (1.0, 2.0) if mark_type == RoadMarkType.BROKEN else None


def test_type_change_to_broken_fills_country_dashes():
    editor = _editor([RoadMark(RoadMarkType.SOLID)])
    editor.set_dash_defaults(_defaults)
    editor.type_combo.setCurrentIndex(editor.type_combo.findData(RoadMarkType.BROKEN))
    assert (editor.marks()[0].line_length, editor.marks()[0].line_space) == (1.0, 2.0)


def test_type_change_keeps_explicit_dashes():
    editor = _editor([RoadMark(RoadMarkType.SOLID_BROKEN, line_length=6.0, line_space=6.0)])
    editor.set_dash_defaults(_defaults)
    editor.type_combo.setCurrentIndex(editor.type_combo.findData(RoadMarkType.BROKEN))
    assert (editor.marks()[0].line_length, editor.marks()[0].line_space) == (6.0, 6.0)
