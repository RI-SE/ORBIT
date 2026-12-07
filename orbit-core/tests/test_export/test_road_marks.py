"""Tests for road mark layout, XML writing, validation and polyline-mark migration."""

import pytest
from lxml import etree

from orbit_core.export.road_marks import (
    add_road_mark_elements,
    mark_line_layout,
    validate_road_marks,
)
from orbit_core.models import Lane, Project, RoadMark, RoadMarkType


def _two_lane_project(lane_mark=RoadMarkType.SOLID, boundary_mark='broken', line_type='lane_boundary'):
    """Old-format project dict: straight road, one boundary polyline 10 px below the centerline."""
    lanes = [
        {'id': 0, 'lane_type': 'none', 'width': 0.0, 'road_mark_type': 'broken'},
        {'id': 1, 'lane_type': 'driving', 'width': 3.5, 'road_mark_type': lane_mark.value},
        {'id': -1, 'lane_type': 'driving', 'width': 3.5, 'road_mark_type': lane_mark.value},
    ]
    return {
        'polylines': [
            {'id': 'cl', 'points': [[0, 0], [100, 0]], 'line_type': 'centerline', 'road_mark_type': 'solid'},
            {'id': 'b1', 'points': [[0, 10], [100, 10]], 'line_type': line_type,
             'road_mark_type': boundary_mark},
        ],
        'roads': [{
            'id': 'r1', 'name': 'R', 'centerline_id': 'cl', 'polyline_ids': ['cl', 'b1'],
            'lane_sections': [
                {'section_number': 1, 's_start': 0.0, 's_end': 50.0, 'lanes': lanes},
                {'section_number': 2, 's_start': 50.0, 's_end': 100.0, 'lanes': lanes},
            ],
        }],
    }


class TestMarkLineLayout:
    def test_single_line_on_border(self):
        assert mark_line_layout(RoadMarkType.BROKEN, -1) == [('B', 0)]

    def test_none_has_no_lines(self):
        assert mark_line_layout(RoadMarkType.NONE, -1) == []

    @pytest.mark.parametrize("lane_id, expected", [
        (-1, [('S', 1), ('B', -1)]),  # right lane: inside is left
        (1, [('S', -1), ('B', 1)]),   # left lane: inside is right
        (0, [('S', 1), ('B', -1)]),   # centre lane: left to right
    ])
    def test_double_line_inside_to_outside(self, lane_id, expected):
        assert mark_line_layout(RoadMarkType.SOLID_BROKEN, lane_id) == expected


def _write(marks, lane_id=-1, default_lane_change='both'):
    """Write a lane's marks and return the <roadMark> elements."""
    parent = etree.Element('lane')
    add_road_mark_elements(parent, Lane(id=lane_id, road_marks=marks), default_lane_change)
    return parent.findall('roadMark')


class TestAddRoadMarkElements:
    def _mark(self, mark_type, **kwargs):
        return _write([RoadMark(mark_type, **kwargs)])[0]

    def test_keyword_only_without_dash(self):
        mark = self._mark(RoadMarkType.BROKEN)
        assert mark.get('type') == 'broken'
        assert mark.find('type') is None

    def test_dash_needs_both_values(self):
        mark = self._mark(RoadMarkType.BROKEN, line_length=3.0)
        assert mark.find('type') is None

    def test_solid_ignores_dash(self):
        mark = self._mark(RoadMarkType.SOLID, line_length=3.0, line_space=3.0)
        assert mark.find('type') is None

    def test_double_line_type_element(self):
        mark = self._mark(RoadMarkType.SOLID_BROKEN, width=0.1, line_length=3.0, line_space=9.0)
        type_elem = mark.find('type')
        assert type_elem.get('name') == 'solid broken'
        assert float(type_elem.get('width')) == pytest.approx(0.3)
        lines = [(float(ln.get('space')), float(ln.get('tOffset'))) for ln in type_elem.findall('line')]
        assert lines == [(0.0, 0.1), (9.0, -0.1)]  # solid inside (left of a right lane)

    def test_multiple_marks_sorted_with_s_offset(self):
        elems = _write([RoadMark(RoadMarkType.BROKEN, s_offset=40.0), RoadMark(RoadMarkType.SOLID)])
        assert [(float(e.get('sOffset')), e.get('type')) for e in elems] == [(0.0, 'solid'), (40.0, 'broken')]

    def test_lane_change_override_and_default(self):
        elems = _write([RoadMark(RoadMarkType.SOLID), RoadMark(RoadMarkType.BROKEN, s_offset=5.0,
                                                               lane_change='increase')],
                       default_lane_change='none')
        assert [e.get('laneChange') for e in elems] == ['none', 'increase']


class TestValidateRoadMarks:
    def test_lossy_types_reported(self):
        project = Project.from_dict(_two_lane_project(lane_mark=RoadMarkType.EDGE, boundary_mark='edge'))
        warnings = validate_road_marks(project)
        assert len(warnings) == 4  # lanes 1 and -1 in two sections
        assert all("'edge' is exported as 'solid'" in w for w in warnings)

    def test_clean_project_passes(self):
        project = Project.from_dict(_two_lane_project(boundary_mark='solid'))
        assert validate_road_marks(project) == []


class TestMigratePolylineRoadMarks:
    def test_boundary_mark_moves_to_lane_in_every_section(self):
        project = Project.from_dict(_two_lane_project(boundary_mark='broken'))
        road = project.roads[0]
        migrated = [lane for section in road.lane_sections for lane in section.lanes
                    if lane.road_mark_type == RoadMarkType.BROKEN and lane.id != 0]
        assert len(migrated) == 2  # one lane, both sections
        assert len({lane.id for lane in migrated}) == 1
        assert len(project.load_notes) == 1
        assert "'solid' -> 'broken'" in project.load_notes[0]

    def test_matching_mark_needs_no_note(self):
        project = Project.from_dict(_two_lane_project(boundary_mark='solid'))
        assert project.load_notes == []

    def test_centerline_mark_is_ignored(self):
        data = _two_lane_project(boundary_mark='solid')
        data['polylines'][0]['road_mark_type'] = 'curb'
        project = Project.from_dict(data)
        assert project.load_notes == []
        assert project.roads[0].lane_sections[0].get_lane(0).road_mark_type == RoadMarkType.BROKEN

    def test_new_files_round_trip_without_notes(self):
        project = Project.from_dict(_two_lane_project(boundary_mark='broken'))
        reloaded = Project.from_dict(project.to_dict())
        assert reloaded.load_notes == []
        assert all('road_mark_type' not in p for p in project.to_dict()['polylines'])

