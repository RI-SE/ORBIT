"""Tests for road marks of OSM-imported roads."""

from orbit_core.importers.osm_road_marks import (
    apply_osm_road_marks,
    centre_mark_type,
    lane_change_mark_types,
    osm_area,
    road_area,
)
from orbit_core.models.country_profile import get_country_profile
from orbit_core.models.lane import Lane, LaneType
from orbit_core.models.lane_section import LaneSection
from orbit_core.models.polyline import RoadMarkType as T
from orbit_core.models.road import RoadType


def _section(*ids):
    section = LaneSection(section_number=1, s_start=0.0, s_end=10.0)
    section.lanes = [Lane(id=i, lane_type=LaneType.DRIVING if i else LaneType.NONE) for i in ids]
    return section


def _marks(section):
    return {lane.id: lane.road_marks[0] for lane in section.lanes}


def test_centre_from_divider_and_overtaking():
    assert centre_mark_type({'divider': 'solid_line'}, 'residential', 1) == T.SOLID
    assert centre_mark_type({'divider': 'no'}, 'primary', 1) == T.NONE
    assert centre_mark_type({'overtaking': 'no'}, 'tertiary', 1) == T.SOLID
    assert centre_mark_type({'overtaking:forward': 'no'}, 'tertiary', 1) == T.BROKEN_SOLID


def test_centre_untagged_by_highway():
    assert centre_mark_type({}, 'secondary', 1) == T.BROKEN
    assert centre_mark_type({}, 'residential', 1) == T.NONE
    assert centre_mark_type({}, 'residential', 2) == T.BROKEN


def test_change_lanes():
    assert lane_change_mark_types(None, 3) == [T.BROKEN, T.BROKEN]
    assert lane_change_mark_types(['yes', 'no'], 2) == [T.BROKEN_SOLID]
    assert lane_change_mark_types(['no', 'yes'], 2) == [T.SOLID_BROKEN]
    assert lane_change_mark_types(['not_right', 'not_left'], 2) == [T.SOLID]


def test_rural_two_way_se():
    section = _section(1, 0, -1)
    apply_osm_road_marks(section, {}, 'secondary', False, 70, get_country_profile('se'))
    marks = _marks(section)
    assert (marks[0].mark_type, marks[0].line_length, marks[0].line_space) == (T.BROKEN, 3.0, 9.0)
    assert (marks[-1].mark_type, marks[-1].line_length, marks[-1].line_space) == (T.BROKEN, 1.0, 2.0)


def test_urban_two_way_se():
    section = _section(1, 0, -1)
    apply_osm_road_marks(section, {}, 'secondary', False, 50, get_country_profile('se'))
    marks = _marks(section)
    assert (marks[0].line_length, marks[0].line_space) == (3.0, 3.0)
    assert marks[1].mark_type == T.SOLID


def test_oneway_lane_lines_and_edges():
    section = _section(0, -1, -2)
    tags = {'change:lanes': 'yes|no'}
    apply_osm_road_marks(section, tags, 'primary', True, 50, get_country_profile('se'))
    marks = _marks(section)
    assert marks[0].mark_type == T.SOLID
    assert marks[-1].mark_type == T.BROKEN_SOLID
    assert marks[-2].mark_type == T.SOLID


def test_osm_area():
    assert osm_area({'source:maxspeed': 'SE:urban'}) == 'urban'
    assert osm_area({'maxspeed': '50', 'maxspeed:type': 'SE:rural'}) == 'rural'
    assert osm_area({'zone:traffic': 'DE:motorway'}) == 'rural'
    assert osm_area({'maxspeed': '70'}) is None
    assert osm_area(None) is None


def test_road_area_precedence():
    assert road_area({'source:maxspeed': 'SE:urban'}, RoadType.RURAL) == 'urban'
    assert road_area({}, RoadType.RURAL) == 'rural'
    assert road_area(None, RoadType.TOWN_LOCAL) == 'urban'
    assert road_area({}, RoadType.UNKNOWN) is None


def test_area_tag_overrides_speed():
    se = get_country_profile('se')
    urban_fast = _section(1, 0, -1)
    apply_osm_road_marks(urban_fast, {'source:maxspeed': 'SE:urban'}, 'secondary', False, 60, se)
    marks = _marks(urban_fast)
    assert (marks[0].line_length, marks[0].line_space) == (3.0, 3.0)
    assert marks[-1].mark_type == T.SOLID
    rural_slow = _section(1, 0, -1)
    apply_osm_road_marks(rural_slow, {'zone:traffic': 'SE:rural'}, 'secondary', False, 40, se)
    marks = _marks(rural_slow)
    assert (marks[0].line_length, marks[0].line_space) == (3.0, 9.0)
    assert marks[-1].mark_type == T.BROKEN


def test_lane_markings_no():
    section = _section(1, 0, -1)
    apply_osm_road_marks(section, {'lane_markings': 'no'}, 'primary', False, 90,
                         get_country_profile('se'))
    assert all(m.mark_type == T.NONE for m in _marks(section).values())
