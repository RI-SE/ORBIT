"""Tests for road mark resolution and validation."""

import pytest

from orbit_core.export.lane_analyzer import LaneAnalyzer
from orbit_core.export.road_marks import (
    boundary_map_for_road,
    effective_lane_mark,
    validate_road_marks,
)
from orbit_core.models import Lane, LaneSection, LaneType, LineType, Polyline, Project, Road, RoadMarkType


def _project(boundary_mark=None, lane_mark=RoadMarkType.SOLID, center_mark=RoadMarkType.BROKEN,
             centerline_mark=RoadMarkType.BROKEN):
    """Straight two-lane road, optionally with one boundary polyline 10 px off the centerline."""
    project = Project()
    centerline = Polyline(id="cl", points=[(0.0, 0.0), (100.0, 0.0)],
                          line_type=LineType.CENTERLINE, road_mark_type=centerline_mark)
    project.add_polyline(centerline)
    polyline_ids = ["cl"]
    if boundary_mark is not None:
        project.add_polyline(Polyline(id="b1", points=[(0.0, 10.0), (100.0, 10.0)],
                                      road_mark_type=boundary_mark))
        polyline_ids.append("b1")
    lanes = [
        Lane(id=0, lane_type=LaneType.NONE, width=0.0, road_mark_type=center_mark),
        Lane(id=1, lane_type=LaneType.DRIVING, width=3.5, road_mark_type=lane_mark),
        Lane(id=-1, lane_type=LaneType.DRIVING, width=3.5, road_mark_type=lane_mark),
    ]
    section = LaneSection(section_number=1, s_start=0.0, s_end=100.0, lanes=lanes)
    project.add_road(Road(id="r1", name="R", centerline_id="cl", polyline_ids=polyline_ids,
                          lane_sections=[section]))
    return project


def _analyzer(project):
    return LaneAnalyzer(project, project.right_hand_traffic, None)


class TestEffectiveLaneMark:
    def test_lane_mark_without_boundary(self):
        lane = Lane(id=1, road_mark_type=RoadMarkType.BROKEN)
        assert effective_lane_mark(lane, None) == RoadMarkType.BROKEN

    def test_boundary_overrides_lane(self):
        project = _project(boundary_mark=RoadMarkType.SOLID_SOLID, lane_mark=RoadMarkType.BROKEN)
        road = project.roads[0]
        boundary_map = boundary_map_for_road(_analyzer(project), road)
        assert len(boundary_map) == 1
        lane_id, info = next(iter(boundary_map.items()))
        lane = road.lane_sections[0].get_lane(lane_id)
        assert effective_lane_mark(lane, info) == RoadMarkType.SOLID_SOLID


class TestValidateRoadMarks:
    def test_consistent_project_passes(self):
        project = _project(boundary_mark=RoadMarkType.SOLID, lane_mark=RoadMarkType.SOLID)
        assert validate_road_marks(project, _analyzer(project)) == []

    def test_boundary_lane_mismatch(self):
        project = _project(boundary_mark=RoadMarkType.BROKEN, lane_mark=RoadMarkType.SOLID)
        warnings = validate_road_marks(project, _analyzer(project))
        assert len(warnings) == 1
        assert "boundary polyline 'broken' overrides lane 'solid'" in warnings[0]

    def test_centerline_center_lane_mismatch(self):
        project = _project(center_mark=RoadMarkType.SOLID, centerline_mark=RoadMarkType.BROKEN)
        warnings = validate_road_marks(project, _analyzer(project))
        assert len(warnings) == 1
        assert "lane 0" in warnings[0]
        assert "center lane 'solid' is exported" in warnings[0]

    @pytest.mark.parametrize("mark", [RoadMarkType.CUSTOM, RoadMarkType.EDGE])
    def test_lossy_types(self, mark):
        project = _project(lane_mark=mark)
        warnings = validate_road_marks(project, _analyzer(project))
        assert len(warnings) == 2  # lanes 1 and -1
        assert all(f"'{mark.value}' is exported as 'solid'" in w for w in warnings)
