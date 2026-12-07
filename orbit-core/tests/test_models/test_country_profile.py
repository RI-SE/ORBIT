"""Tests for country road-mark profiles."""

import json

import pytest

from orbit_core.models import country_profile as cp
from orbit_core.models.lane import Lane, LaneType, RoadMark
from orbit_core.models.lane_section import LaneSection
from orbit_core.models.polyline import RoadMarkType


@pytest.fixture(autouse=True)
def clear_cache():
    cp.get_country_profile.cache_clear()
    yield
    cp.get_country_profile.cache_clear()


def _section(*ids):
    section = LaneSection(section_number=1, s_start=0.0, s_end=10.0)
    section.lanes = [Lane(id=i, lane_type=LaneType.DRIVING if i else LaneType.NONE) for i in ids]
    return section


def test_se_centre_line_by_speed():
    se = cp.get_country_profile('se')
    urban, rural = se.mark_spec(cp.ROLE_CENTER, 50), se.mark_spec(cp.ROLE_CENTER, 70)
    assert (urban.length, urban.space) == (3.0, 3.0)
    assert (rural.length, rural.space) == (3.0, 9.0)


def test_se_edge_line_type_by_speed():
    se = cp.get_country_profile('SE ')
    assert se.new_mark(cp.ROLE_EDGE, 40).mark_type == RoadMarkType.SOLID
    edge = se.new_mark(cp.ROLE_EDGE, 90)
    assert edge.mark_type == RoadMarkType.BROKEN
    assert (edge.line_length, edge.line_space, edge.width) == (1.0, 2.0, 0.10)


def test_unknown_speed_uses_catch_all_band():
    assert cp.get_country_profile('se').mark_spec(cp.ROLE_LANE, None).space == 9.0


def test_unknown_country_falls_back_to_generic():
    profile = cp.get_country_profile('xx')
    assert profile.profile_id == cp.GENERIC_PROFILE_ID
    assert profile.mark_spec(cp.ROLE_LANE, 50).length == 3.0


def test_user_profile_overrides_app(tmp_path, monkeypatch):
    (tmp_path / 'se.json').write_text(json.dumps(
        {'road_marks': {'lane': [{'max_speed': None, 'length': 5, 'space': 7}]}}))
    monkeypatch.setattr(cp, 'USER_COUNTRIES_PATH', tmp_path)
    assert cp.get_country_profile('se').mark_spec(cp.ROLE_LANE, 50).length == 5


def test_apply_defaults_keeps_explicit_and_skips_solid():
    se = cp.get_country_profile('se')
    explicit = RoadMark(RoadMarkType.BROKEN, line_length=6.0, line_space=6.0)
    solid = RoadMark(RoadMarkType.SOLID)
    se.apply_defaults(explicit, cp.ROLE_LANE, 90)
    se.apply_defaults(solid, cp.ROLE_LANE, 90)
    assert (explicit.line_length, explicit.line_space) == (6.0, 6.0)
    assert solid.line_length is None


def test_dash_pattern_only_for_broken_types():
    se = cp.get_country_profile('se')
    assert se.dash_pattern(cp.ROLE_LANE, 90, RoadMarkType.SOLID_BROKEN) == (3.0, 9.0)
    assert se.dash_pattern(cp.ROLE_LANE, 90, RoadMarkType.SOLID) is None


def test_mark_role():
    two_way = _section(2, 1, 0, -1, -2)
    lanes = {lane.id: lane for lane in two_way.lanes}
    assert cp.mark_role(lanes[0], two_way) == cp.ROLE_CENTER
    assert cp.mark_role(lanes[-1], two_way) == cp.ROLE_LANE
    assert cp.mark_role(lanes[2], two_way) == cp.ROLE_EDGE
    one_way = _section(0, -1)
    assert cp.mark_role(one_way.lanes[0], one_way) == cp.ROLE_EDGE
