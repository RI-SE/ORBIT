"""Tests for updating road marks of existing roads from the country profile."""

from orbit_core.models import Project, Road
from orbit_core.models.country_profile import get_country_profile
from orbit_core.models.lane import Lane, LaneType, RoadMark
from orbit_core.models.lane_section import LaneSection
from orbit_core.models.polyline import RoadMarkType as T
from orbit_core.models.road import RoadType
from orbit_core.road_marks_update import (
    recover_osm_tags,
    update_project_road_marks,
    update_road_marks,
)

SE = get_country_profile('se')


def _road(*lanes, road_type=RoadType.RURAL, speed=70.0, **kwargs):
    section = LaneSection(section_number=1, s_start=0.0, s_end=10.0)
    section.lanes = list(lanes)
    road = Road(name=kwargs.pop('name', 'r'), road_type=road_type, speed_limit=speed, **kwargs)
    road.lane_sections = [section]
    return road


def _lane(lane_id, mark_type=T.SOLID, lane_type=LaneType.DRIVING, **mark):
    return Lane(id=lane_id, lane_type=LaneType.NONE if lane_id == 0 else lane_type,
                road_marks=[RoadMark(mark_type, **mark)])


def _marks(road):
    return {lane.id: lane.road_marks for lane in road.lane_sections[0].lanes}


def test_fill_only_sets_unset_dashes():
    road = _road(_lane(1, T.SOLID), _lane(0, T.BROKEN), _lane(-1, T.BROKEN, line_length=6.0, line_space=6.0))
    result = update_road_marks(road, SE, rebuild=False)
    marks = _marks(road)
    assert (marks[0][0].line_length, marks[0][0].line_space) == (3.0, 9.0)
    assert marks[-1][0].line_length == 6.0
    assert marks[1][0].mark_type == T.SOLID and marks[1][0].line_length is None
    assert (result.roads, result.marks) == (1, 1)


def test_rebuild_without_tags_uses_road_type():
    rural = _road(_lane(1), _lane(0, T.NONE), _lane(-1))
    update_road_marks(rural, SE, rebuild=True)
    centre = _marks(rural)[0][0]
    assert (centre.mark_type, centre.line_length, centre.line_space) == (T.BROKEN, 3.0, 9.0)
    town = _road(_lane(1), _lane(0, T.BROKEN), _lane(-1), road_type=RoadType.TOWN, speed=50.0)
    update_road_marks(town, SE, rebuild=True)
    assert _marks(town)[0][0].mark_type == T.NONE


def test_rural_road_type_beats_low_speed():
    road = _road(_lane(1), _lane(0, T.NONE), _lane(-1, T.SOLID), speed=50.0)
    update_road_marks(road, SE, rebuild=True)
    marks = _marks(road)
    assert (marks[0][0].line_length, marks[0][0].line_space) == (3.0, 9.0)
    edge = marks[-1][0]
    assert (edge.mark_type, edge.line_length, edge.line_space) == (T.BROKEN, 1.0, 2.0)


def test_zone_tag_beats_road_type():
    road = _road(_lane(1), _lane(0, T.NONE), _lane(-1), speed=50.0)
    update_road_marks(road, SE, rebuild=True, tags={'highway': 'primary', 'zone:traffic': 'SE:urban'})
    assert _marks(road)[-1][0].mark_type == T.SOLID


def test_rebuild_with_tags_matches_import():
    road = _road(_lane(1), _lane(0, T.NONE), _lane(-1), road_type=RoadType.TOWN, speed=60.0)
    update_road_marks(road, SE, rebuild=True, tags={'highway': 'tertiary', 'source:maxspeed': 'SE:urban'})
    marks = _marks(road)
    assert (marks[0][0].mark_type, marks[0][0].line_space) == (T.BROKEN, 3.0)
    assert marks[-1][0].mark_type == T.SOLID


def test_rebuild_keeps_multi_mark_lanes_and_non_carriageway():
    multi = Lane(id=-1, lane_type=LaneType.DRIVING,
                 road_marks=[RoadMark(T.SOLID), RoadMark(T.BROKEN, s_offset=5.0)])
    sidewalk = _lane(-2, T.CURB, lane_type=LaneType.SIDEWALK)
    road = _road(_lane(1), _lane(0, T.NONE), multi, sidewalk)
    result = update_road_marks(road, SE, rebuild=True)
    marks = _marks(road)
    assert [m.mark_type for m in marks[-1]] == [T.SOLID, T.BROKEN]
    assert marks[-2][0].mark_type == T.CURB
    assert result.skipped_lanes == 1


def test_recover_tags_by_way_id_and_name():
    project = Project()
    source = _road(_lane(0), _lane(-1), name='Main [OSM 42] (seg 1/2)')
    source.osm_way_id, source.osm_tags = 42, {'highway': 'primary'}
    by_name = _road(_lane(0), _lane(-1), name='Main [OSM 42] (seg 2/2)')
    by_id = _road(_lane(0), _lane(-1), name='x')
    by_id.osm_way_id = 42
    project.roads = [source, by_name, by_id]
    assert recover_osm_tags(by_name, project) == {'highway': 'primary'}
    assert recover_osm_tags(by_id, project) == {'highway': 'primary'}
    assert recover_osm_tags(_road(_lane(0), name='plain'), project) is None


def test_update_project_sums_results():
    project = Project()
    project.roads = [_road(_lane(1), _lane(0, T.NONE), _lane(-1)) for _ in range(2)]
    result = update_project_road_marks(project, SE, True, project.roads)
    assert result.roads == 2


def test_split_segments_keep_osm_tags():
    from orbit_core.importers.osm_to_orbit import _create_split_segment_entities
    from orbit_core.models.polyline import Polyline

    source = _road(_lane(0), _lane(-1), name='Main')
    source.osm_tags, source.osm_way_id = {'highway': 'primary'}, 42
    centerline = Polyline(points=[(0, 0), (1, 0), (2, 0)], osm_node_ids=[1, 2, 3])
    segment, *_ = _create_split_segment_entities(source, centerline, 0, 1, 1, 2, 42, 10, 10)
    assert segment.osm_tags == {'highway': 'primary'} and segment.osm_tags is not source.osm_tags
    assert segment.osm_way_id == 42
