"""Regression tests for LanePropertiesDialog on connecting-road lanes.

Connecting roads are listed in the road tree as ordinary roads, so editing one
of their lanes opens the dialog with a road_id and no connecting_road. The
dialog auto-detects the connecting road and skips the road-lane-only sections
(boundary polylines), so accept() must not touch the boundary combo. See the
crash: AttributeError: 'LanePropertiesDialog' object has no attribute
'outer_boundary_combo' when accepting a lane of a connecting road (e.g. road
"31", "CR 2", in BorasEkas_small.orbit).
"""

import pytest
from PyQt6.QtWidgets import QApplication

from orbit.gui.dialogs.lane_properties_dialog import LanePropertiesDialog
from orbit_core.models import Lane, LaneType, LineType, Polyline, Project, RoadMark, RoadMarkType
from orbit_core.models.lane import BoundaryMode
from orbit_core.models.lane_section import LaneSection
from orbit_core.models.road import Road


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _lanes():
    return [
        Lane(id=-1, width=3.5),
        Lane(id=0, width=0.0, lane_type=LaneType.NONE),
        Lane(id=1, width=3.5),
    ]


@pytest.fixture
def project_with_cr():
    project = Project()
    regular = Road(id="r1", name="Main", centerline_id="r1")
    regular.lane_sections = [LaneSection(section_number=1, s_start=0.0, s_end=100.0, lanes=_lanes())]
    project.add_road(regular)

    # A LANE_BOUNDARY polyline assigned to the regular road, for the boundary test
    boundary = Polyline(id="b1", points=[(0.0, 0.0), (100.0, 0.0)], line_type=LineType.LANE_BOUNDARY)
    project.add_polyline(boundary)
    regular.polyline_ids = ["b1"]

    connecting = Road(id="cr1", name="CR 1", junction_id="j1")
    connecting.lane_sections = [LaneSection(section_number=1, s_start=0.0, s_end=50.0, lanes=_lanes())]
    project.add_road(connecting)
    return project


class TestConnectingRoadLaneViaRoadId:
    """The road tree opens a connecting road's lane with road_id and connecting_road=None."""

    def test_dialog_detects_connecting_road(self, qapp, project_with_cr):
        project = project_with_cr
        lane = project.get_road("cr1").get_lane(-1)
        dialog = LanePropertiesDialog(lane, project, "cr1", None)
        assert dialog.connecting_road is project.get_road("cr1")
        # The road-lane-only sections must not be built for a connecting road lane
        assert not hasattr(dialog, "outer_boundary_combo")

    def test_accept_does_not_raise(self, qapp, project_with_cr):
        """Regression: accept() used to raise AttributeError: outer_boundary_combo."""
        project = project_with_cr
        lane = project.get_road("cr1").get_lane(-1)
        dialog = LanePropertiesDialog(lane, project, "cr1", None)
        dialog.accept()

    def test_road_mark_change_is_saved(self, qapp, project_with_cr):
        project = project_with_cr
        lane = project.get_road("cr1").get_lane(-1)
        dialog = LanePropertiesDialog(lane, project, "cr1", None)
        dialog.road_marks_editor.set_marks([RoadMark(RoadMarkType.BROKEN)])
        dialog.accept()
        assert [m.mark_type for m in lane.road_marks] == [RoadMarkType.BROKEN]

    def test_explicit_connecting_road_with_road_id_does_not_raise(self, qapp, project_with_cr):
        project = project_with_cr
        lane = project.get_road("cr1").get_lane(1)
        dialog = LanePropertiesDialog(lane, project, "cr1", connecting_road=project.get_road("cr1"))
        dialog.accept()


class TestRegularRoadLaneBoundary:
    """The new guards must not skip boundary saving for regular road lanes."""

    def test_boundary_combo_listed_and_saved(self, qapp, project_with_cr):
        project = project_with_cr
        lane = project.get_road("r1").get_lane(-1)
        dialog = LanePropertiesDialog(lane, project, "r1", None)
        assert hasattr(dialog, "outer_boundary_combo")
        # The road's LANE_BOUNDARY polyline is offered, and selecting it is saved
        set_by_data = dialog.outer_boundary_combo.findData("b1")
        assert set_by_data >= 0
        dialog.outer_boundary_combo.setCurrentIndex(set_by_data)
        dialog.accept()
        assert lane.right_boundary_id == "b1"
        assert lane.left_boundary_id is None
        assert lane.boundary_mode == BoundaryMode.EXPLICIT

    def test_unassigned_boundary_clears_id(self, qapp, project_with_cr):
        project = project_with_cr
        lane = project.get_road("r1").get_lane(1)
        lane.left_boundary_id = "b1"
        dialog = LanePropertiesDialog(lane, project, "r1", None)
        assert dialog.outer_boundary_combo.findData("b1") >= 0
        dialog.outer_boundary_combo.setCurrentIndex(0)  # (Not assigned)
        dialog.accept()
        assert lane.left_boundary_id is None
        assert lane.boundary_mode == BoundaryMode.OFFSET
