"""Tests for the Update Road Markings dialog and its undo command."""

from types import SimpleNamespace

from PyQt6.QtWidgets import QApplication, QDialogButtonBox

from orbit.gui.dialogs.update_road_marks_dialog import UpdateRoadMarksDialog
from orbit.gui.undo_commands import ModifyRoadMarksCommand, snapshot_road_marks
from orbit_core.models import Project, Road, RoadMark, RoadMarkType
from orbit_core.models.country_profile import get_country_profile
from orbit_core.models.lane import Lane, LaneType
from orbit_core.models.lane_section import LaneSection
from orbit_core.road_marks_update import MarkUpdateResult

_app = QApplication.instance() or QApplication([])


def _dialog(selected_count=0, marks=3):
    calls = []

    def preview(selected_only, rebuild):
        calls.append((selected_only, rebuild))
        return MarkUpdateResult(roads=1, marks=marks, skipped_lanes=1)

    return UpdateRoadMarksDialog(get_country_profile('se'), selected_count, preview), calls


def test_dialog_defaults_and_summary():
    dialog, calls = _dialog()
    assert not dialog.selected_radio.isEnabled()
    assert not dialog.selected_only() and not dialog.rebuild()
    dialog.rebuild_radio.setChecked(True)
    assert calls[-1] == (False, True)
    assert "3 lane marking(s) on 1 road(s)" in dialog.summary_label.text()
    assert "Sweden" in dialog.findChildren(type(dialog.summary_label))[0].text()


def test_dialog_prefers_selection_and_disables_ok_when_nothing_changes():
    dialog, _ = _dialog(selected_count=2, marks=0)
    assert dialog.selected_only()
    assert not dialog._button_box.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


def test_undo_restores_marks_in_place():
    road = Road(name='r')
    section = LaneSection(section_number=1, s_start=0.0, s_end=10.0)
    lane = Lane(id=-1, lane_type=LaneType.DRIVING, road_marks=[RoadMark(RoadMarkType.SOLID)])
    section.lanes = [lane]
    road.lane_sections = [section]
    project = Project()
    project.roads = [road]
    refreshed = []
    window = SimpleNamespace(project=project, get_current_scale=lambda: (1.0, 1.0),
                             refresh_road_graphics=lambda r, s: refreshed.append(r.id),
                             _refresh_trees=lambda: None)
    old = snapshot_road_marks([road])
    lane.road_marks = [RoadMark(RoadMarkType.BROKEN, line_length=3.0, line_space=9.0)]
    cmd = ModifyRoadMarksCommand(window, old, snapshot_road_marks([road]))
    cmd.redo()  # first redo is a no-op: the change is already applied
    cmd.undo()
    assert lane.road_marks[0].mark_type == RoadMarkType.SOLID
    cmd.redo()
    assert (lane.road_marks[0].mark_type, lane.road_marks[0].line_space) == (RoadMarkType.BROKEN, 9.0)
    assert project.roads[0] is road and refreshed == [road.id, road.id]
