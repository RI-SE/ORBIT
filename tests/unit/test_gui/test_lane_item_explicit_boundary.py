"""Explicit outer-boundary lanes must start their inner edge on the same side as width-based lanes."""

import pytest
from PyQt6.QtWidgets import QApplication, QGraphicsScene

from orbit.gui.graphics.lane_item import RoadLanesGraphicsItem
from orbit_core.models import BoundaryMode, Lane, LaneSection, LaneType, LineType, Polyline, Project, Road

_app = QApplication.instance() or QApplication([])

M_PER_PX = 0.1  # 3.5 m lane = 35 px


@pytest.mark.parametrize("outer_id, boundary_y, inner_y", [
    (2, -70.0, -35.0),   # left lane 2: left of +x travel is up (negative y)
    (-2, 70.0, 35.0),    # right lane -2
])
def test_explicit_lane_inner_edge_side(outer_id, boundary_y, inner_y):
    project = Project()
    project.add_polyline(Polyline(id="cl", points=[(0.0, 0.0), (100.0, 0.0)], line_type=LineType.CENTERLINE))
    project.add_polyline(Polyline(id="b", points=[(0.0, boundary_y), (100.0, boundary_y)]))
    inner_id = 1 if outer_id > 0 else -1
    outer = Lane(id=outer_id, lane_type=LaneType.DRIVING, width=3.5, boundary_mode=BoundaryMode.EXPLICIT)
    if outer_id > 0:
        outer.left_boundary_id = "b"
    else:
        outer.right_boundary_id = "b"
    lanes = [Lane(id=0, lane_type=LaneType.NONE, width=0.0),
             Lane(id=inner_id, lane_type=LaneType.DRIVING, width=3.5), outer]
    road = Road(id="r", centerline_id="cl", polyline_ids=["cl", "b"],
                lane_sections=[LaneSection(section_number=1, s_start=0.0, s_end=100.0, lanes=lanes)])
    project.add_road(road)
    item = RoadLanesGraphicsItem(road, project.get_polyline("cl"), QGraphicsScene(),
                                 (M_PER_PX, M_PER_PX), project=project)

    polygon, outer_edge = item._compute_explicit_boundary_polygon(
        outer, sorted(lanes, key=lambda lane: abs(lane.id)), project.get_polyline("cl").points, M_PER_PX)

    assert {y for _, y in outer_edge} == {boundary_y}
    inner_ys = {round(y, 6) for _, y in polygon} - {boundary_y}
    assert inner_ys == {inner_y}
