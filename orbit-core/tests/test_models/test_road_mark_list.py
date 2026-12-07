"""Tests for a lane's list of road marks: serialization, section split and merge."""

from orbit_core.models import Lane, LaneSection, LaneType, Project, Road, RoadMark, RoadMarkType
from orbit_core.models.lane import concat_road_marks, split_road_marks

SOLID, BROKEN, NONE = RoadMarkType.SOLID, RoadMarkType.BROKEN, RoadMarkType.NONE


def _layout(marks):
    return [(m.s_offset, m.mark_type) for m in marks]


class TestSerialization:
    def test_round_trip_keeps_all_marks(self):
        lane = Lane(id=-1, road_marks=[RoadMark(SOLID), RoadMark(BROKEN, s_offset=20.0, color="yellow",
                                                                  lane_change="none", line_length=3.0,
                                                                  line_space=9.0)])
        restored = Lane.from_dict(lane.to_dict())
        assert restored.road_marks == lane.road_marks

    def test_legacy_flat_keys_become_one_mark(self):
        lane = Lane.from_dict({'id': -1, 'lane_type': 'driving', 'width': 3.5,
                               'road_mark_type': 'broken', 'road_mark_color': 'yellow',
                               'road_mark_line_length': 3.0, 'road_mark_line_space': 9.0})
        assert lane.road_marks == [RoadMark(BROKEN, color='yellow', line_length=3.0, line_space=9.0)]


class TestSplitRoadMarks:
    def test_mark_in_effect_continues_after_split(self):
        first, second = split_road_marks([RoadMark(SOLID), RoadMark(BROKEN, s_offset=20.0)], 30.0)
        assert _layout(first) == [(0.0, SOLID), (20.0, BROKEN)]
        assert _layout(second) == [(0.0, BROKEN)]

    def test_later_marks_shift_to_new_section(self):
        first, second = split_road_marks([RoadMark(SOLID), RoadMark(BROKEN, s_offset=20.0)], 10.0)
        assert _layout(first) == [(0.0, SOLID)]
        assert _layout(second) == [(0.0, SOLID), (10.0, BROKEN)]

    def test_split_on_mark_start(self):
        first, second = split_road_marks([RoadMark(SOLID), RoadMark(BROKEN, s_offset=20.0)], 20.0)
        assert _layout(first) == [(0.0, SOLID)]
        assert _layout(second) == [(0.0, BROKEN)]


class TestConcatRoadMarks:
    def test_repeat_at_section_boundary_dropped(self):
        joined = concat_road_marks([([RoadMark(SOLID), RoadMark(BROKEN, s_offset=20.0)], 0.0),
                                    ([RoadMark(BROKEN)], 30.0)])
        assert _layout(joined) == [(0.0, SOLID), (20.0, BROKEN)]

    def test_change_at_boundary_kept(self):
        joined = concat_road_marks([([RoadMark(SOLID)], 0.0), ([RoadMark(NONE)], 30.0)])
        assert _layout(joined) == [(0.0, SOLID), (30.0, NONE)]

    def test_split_then_concat_restores(self):
        marks = [RoadMark(SOLID), RoadMark(BROKEN, s_offset=20.0), RoadMark(NONE, s_offset=50.0)]
        first, second = split_road_marks(marks, 35.0)
        assert concat_road_marks([(first, 0.0), (second, 35.0)]) == marks


def _road(marks, s_end=300.0):
    lanes = [Lane(id=0, lane_type=LaneType.NONE, width=0.0),
             Lane(id=-1, lane_type=LaneType.DRIVING, width=3.5, road_marks=marks)]
    return Road(id="r", lane_sections=[LaneSection(section_number=1, s_start=0.0, s_end=s_end, lanes=lanes)])


class TestSectionSplitAndMerge:
    def test_section_split_divides_marks_in_metres(self):
        road = _road([RoadMark(SOLID), RoadMark(BROKEN, s_offset=5.0)])
        points = [(0.0, 0.0), (100.0, 0.0), (200.0, 0.0), (300.0, 0.0)]
        assert road.split_section_at_point(1, points, m_per_px=0.1)  # split at 100 px = 10 m
        first, second = (section.get_lane(-1).road_marks for section in road.lane_sections)
        assert _layout(first) == [(0.0, SOLID), (5.0, BROKEN)]
        assert _layout(second) == [(0.0, BROKEN)]

    def test_merge_joins_marks_in_metres(self):
        project = Project()
        road = _road([RoadMark(SOLID)])
        road.split_section_at_point(1, [(0.0, 0.0), (100.0, 0.0), (300.0, 0.0)], m_per_px=0.1)
        road.lane_sections[1].get_lane(-1).road_marks = [RoadMark(BROKEN)]
        project.add_road(road)
        merged = project.merge_lane_sections("r", [1, 2], {}, m_per_px=0.1)
        assert _layout(merged.lane_sections[0].get_lane(-1).road_marks) == [(0.0, SOLID), (10.0, BROKEN)]

    def test_merge_shifts_materials_and_heights_in_metres(self):
        project = Project()
        road = _road([RoadMark(SOLID)])
        road.split_section_at_point(1, [(0.0, 0.0), (100.0, 0.0), (300.0, 0.0)], m_per_px=0.1)
        lane = road.lane_sections[1].get_lane(-1)
        lane.materials = [(2.0, 0.8, 0.02, 'asphalt')]
        lane.heights = [(1.0, 0.0, 0.1)]
        project.add_road(road)
        merged = project.merge_lane_sections("r", [1, 2], {}, m_per_px=0.1).lane_sections[0].get_lane(-1)
        assert merged.materials == [(12.0, 0.8, 0.02, 'asphalt')]  # 2 m + 100 px * 0.1 m/px
        assert merged.heights == [(11.0, 0.0, 0.1)]
