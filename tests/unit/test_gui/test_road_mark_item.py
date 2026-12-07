"""Tests for road mark graphics and the lane edges they are drawn on."""

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QGraphicsScene

from orbit.gui.graphics.connecting_road_item import ConnectingRoadLanesGraphicsItem
from orbit.gui.graphics.lane_item import RoadLanesGraphicsItem
from orbit.gui.graphics.road_mark_item import MARK_COLORS, create_road_mark_items
from orbit_core.models import Lane, LaneSection, LaneType, LineType, Polyline, Project, Road, RoadMark, RoadMarkType

_app = QApplication.instance() or QApplication([])

EDGE = [(0.0, 0.0), (100.0, 0.0)]
M_PER_PX = 0.1


def _lane(mark=RoadMarkType.SOLID, lane_id=-1, **mark_kwargs):
    return Lane(id=lane_id, lane_type=LaneType.DRIVING, width=3.5, road_marks=[RoadMark(mark, **mark_kwargs)])


class TestCreateRoadMarkItems:
    def test_none_draws_nothing(self):
        assert create_road_mark_items(EDGE, _lane(RoadMarkType.NONE), M_PER_PX) == []

    def test_solid_uses_real_width_and_colour(self):
        items = create_road_mark_items(EDGE, _lane(color="yellow", width=0.2),
                                       M_PER_PX)
        assert len(items) == 1
        pen = items[0].pen()
        assert pen.widthF() == pytest.approx(2.0)  # 0.2 m / 0.1 m/px
        assert pen.color() == MARK_COLORS['yellow']
        assert pen.style() == Qt.PenStyle.SolidLine

    def test_broken_dash_in_metres(self):
        items = create_road_mark_items(EDGE, _lane(RoadMarkType.BROKEN, width=0.2), M_PER_PX)
        # 3 m line / 3 m gap at 0.1 m/px is 30 px each, in units of the 2 px pen width
        assert items[0].pen().dashPattern() == pytest.approx([15.0, 15.0])

    def test_lane_dash_lengths_used(self):
        lane = _lane(RoadMarkType.BROKEN, width=0.2, line_length=1.0,
                     line_space=2.0)
        items = create_road_mark_items(EDGE, lane, M_PER_PX)
        assert items[0].pen().dashPattern() == pytest.approx([5.0, 10.0])

    @pytest.mark.parametrize("mark, styles", [
        (RoadMarkType.SOLID_SOLID, [False, False]),
        (RoadMarkType.SOLID_BROKEN, [False, True]),
        (RoadMarkType.BROKEN_SOLID, [True, False]),
    ])
    def test_double_lines(self, mark, styles):
        items = create_road_mark_items(EDGE, _lane(mark), M_PER_PX)
        assert [item.pen().style() == Qt.PenStyle.CustomDashLine for item in items] == styles
        # Right lane: first (inside) line is left of s, i.e. up (smaller y) on screen
        assert items[0].path().pointAtPercent(0.5).y() < items[1].path().pointAtPercent(0.5).y()

    def test_double_line_order_flips_for_left_lanes(self):
        items = create_road_mark_items(EDGE, _lane(RoadMarkType.SOLID_BROKEN, lane_id=1), M_PER_PX)
        solid, broken = items
        assert solid.pen().style() == Qt.PenStyle.SolidLine
        assert solid.path().pointAtPercent(0.5).y() > broken.path().pointAtPercent(0.5).y()

    def test_each_mark_drawn_over_its_s_range(self):
        lane = Lane(id=-1, width=3.5, road_marks=[RoadMark(RoadMarkType.SOLID),
                                                  RoadMark(RoadMarkType.NONE, s_offset=4.0),
                                                  RoadMark(RoadMarkType.BROKEN, s_offset=6.0)])
        solid, broken = create_road_mark_items(EDGE, lane, M_PER_PX)  # edge is 10 m long
        assert solid.path().boundingRect().right() == pytest.approx(40.0)
        assert broken.path().boundingRect().left() == pytest.approx(60.0)
        assert broken.pen().style() == Qt.PenStyle.CustomDashLine

    def test_marks_beyond_edge_are_skipped(self):
        lane = Lane(id=-1, width=3.5, road_marks=[RoadMark(RoadMarkType.SOLID),
                                                  RoadMark(RoadMarkType.BROKEN, s_offset=20.0),
                                                  RoadMark(RoadMarkType.SOLID, s_offset=30.0)])
        assert len(create_road_mark_items(EDGE, lane, M_PER_PX)) == 1

    def test_thin_mark_has_minimum_width(self):
        items = create_road_mark_items(EDGE, _lane(width=0.01), 1.0)
        assert items[0].pen().widthF() >= 1.5


class TestRoadLanesMarks:
    def _road_lanes(self, show_road_marks):
        project = Project()
        project.add_polyline(Polyline(id="cl", points=[(0.0, 0.0), (100.0, 0.0)],
                                      line_type=LineType.CENTERLINE))
        lanes = [
            Lane(id=0, lane_type=LaneType.NONE, width=0.0, road_marks=[RoadMark(RoadMarkType.BROKEN)]),
            Lane(id=-1, lane_type=LaneType.DRIVING, width=3.5, road_marks=[RoadMark(RoadMarkType.SOLID)]),
            Lane(id=1, lane_type=LaneType.DRIVING, width=3.5, road_marks=[RoadMark(RoadMarkType.NONE)]),
        ]
        road = Road(id="r1", centerline_id="cl", polyline_ids=["cl"],
                    lane_sections=[LaneSection(section_number=1, s_start=0.0, s_end=100.0, lanes=lanes)])
        project.add_road(road)
        scene = QGraphicsScene()
        item = RoadLanesGraphicsItem(road, project.get_polyline("cl"), scene, (M_PER_PX, M_PER_PX),
                                     project=project, show_road_marks=show_road_marks)
        return item, scene

    def test_hidden_by_default(self):
        item, _ = self._road_lanes(show_road_marks=False)
        assert item.road_marks.items == []

    def test_toggle_draws_center_and_lane_marks(self):
        item, scene = self._road_lanes(show_road_marks=False)
        item.set_road_marks_visible(True)
        assert len(item.road_marks.items) == 2  # center broken + lane -1 solid; lane 1 is NONE
        assert all(mark.scene() is scene for mark in item.road_marks.items)
        item.set_road_marks_visible(False)
        assert item.road_marks.items == []

    def test_outer_edge_is_lane_width_from_centerline(self):
        item, _ = self._road_lanes(show_road_marks=True)
        edges = {lane.id: edge for lane, edge, _, _ in item.road_marks.edges}
        # 3.5 m at 0.1 m/px is 35 px; right lane (-1) is below in screen coords
        assert [abs(y) for _, y in edges[-1]] == pytest.approx([35.0, 35.0])
        assert [abs(y) for _, y in edges[1]] == pytest.approx([35.0, 35.0])
        assert edges[-1][0][1] == pytest.approx(-edges[1][0][1])

    def test_remove_clears_marks(self):
        item, _ = self._road_lanes(show_road_marks=True)
        item.remove()
        assert item.road_marks.items == []


class TestConnectingRoadMarks:
    def _cr_lanes(self, show_road_marks):
        road = Road(id="cr1", junction_id="j1", inline_path=[(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)],
                    cr_lane_count_left=1, cr_lane_count_right=1)
        road.ensure_cr_lanes_initialized()
        for lane in road.lane_sections[0].lanes:
            lane.road_marks = [RoadMark(RoadMarkType.BROKEN)]
        scene = QGraphicsScene()
        item = ConnectingRoadLanesGraphicsItem(road, scene, (M_PER_PX, M_PER_PX),
                                               show_road_marks=show_road_marks)
        return item, road

    def test_lane_and_centre_edges_drawn(self):
        item, road = self._cr_lanes(show_road_marks=True)
        drawn_ids = sorted(lane.id for lane, _, _, _ in item.road_marks.edges)
        assert drawn_ids == sorted(lane.id for lane in road.lane_sections[0].lanes)
        assert 0 in drawn_ids
        assert len(item.road_marks.items) == len(drawn_ids)

    def test_toggle_and_remove(self):
        item, _ = self._cr_lanes(show_road_marks=False)
        assert item.road_marks.items == []
        item.set_road_marks_visible(True)
        assert item.road_marks.items
        item.remove()
        assert item.road_marks.items == []


class TestExplicitEdgeOrientation:
    def test_reversed_boundary_is_turned_along_centerline(self):
        from orbit.gui.graphics.lane_item import _along
        assert _along([(100.0, 5.0), (0.0, 5.0)], [(0.0, 0.0), (100.0, 0.0)]) == [(0.0, 5.0), (100.0, 5.0)]

    def test_aligned_boundary_unchanged(self):
        from orbit.gui.graphics.lane_item import _along
        assert _along([(0.0, 5.0), (100.0, 5.0)], [(0.0, 0.0), (100.0, 0.0)]) == [(0.0, 5.0), (100.0, 5.0)]
