"""
Road marks for OSM-imported roads: mark types from OSM tags, dashes and widths from the country profile.

OSM tags used (OSM has no dash-length tags):
- lane_markings=no: no marks at all.
- divider=*, overtaking[:forward|:backward]=no: centre line of two-way roads.
- change:lanes[:forward|:backward]=*: lines between lanes of the same direction.
- maxspeed, maxspeed:type, source:maxspeed, zone:traffic, zone:maxspeed = <CC>:urban|rural|...:
  built-up area or not, which selects the profile band when present. Without such a tag the
  road type decides, and only roads of unknown type fall back to the speed limit.
Lane order of :lanes tags is assumed to run from the centre outwards (right-hand traffic).
"""

from typing import Dict, List, Optional

from orbit_core.models.country_profile import (
    ROLE_CENTER,
    ROLE_EDGE,
    ROLE_LANE,
    CountryProfile,
)
from orbit_core.models.lane_section import LaneSection
from orbit_core.models.polyline import RoadMarkType
from orbit_core.models.road import RoadType

DIVIDER_MARK_TYPES: Dict[str, RoadMarkType] = {
    'no': RoadMarkType.NONE,
    'dashed_line': RoadMarkType.BROKEN,
    'solid_line': RoadMarkType.SOLID,
    'double_solid_line': RoadMarkType.SOLID_SOLID,
    'dashed_line_solid_line': RoadMarkType.BROKEN_SOLID,
    'solid_line_dashed_line': RoadMarkType.SOLID_BROKEN,
}

#: Highway types that usually have a centre line when two-way and untagged.
MARKED_CENTRE_HIGHWAYS = {
    'motorway', 'trunk', 'primary', 'secondary', 'tertiary',
    'motorway_link', 'trunk_link', 'primary_link', 'secondary_link', 'tertiary_link',
}

#: Tags whose value may be an implicit zone like "SE:urban", in order of precedence.
AREA_TAGS = ('zone:traffic', 'source:maxspeed', 'maxspeed:type', 'zone:maxspeed', 'maxspeed')
#: Implicit zone suffixes mapped to profile areas.
ZONE_AREAS = {
    'urban': 'urban', 'zone30': 'urban', 'zone20': 'urban', 'living_street': 'urban',
    'rural': 'rural', 'motorway': 'rural', 'trunk': 'rural', 'motorroad': 'rural',
}

#: Area implied by the OpenDRIVE road type when no zone tag says otherwise.
#: Coarse: the OSM import labels primary/secondary/trunk as rural even inside towns.
ROAD_TYPE_AREAS: Dict[RoadType, str] = {
    RoadType.RURAL: 'rural', RoadType.MOTORWAY: 'rural',
    RoadType.TOWN: 'urban', RoadType.LOW_SPEED: 'urban',
    RoadType.TOWN_EXPRESSWAY: 'urban', RoadType.TOWN_COLLECTOR: 'urban',
    RoadType.TOWN_ARTERIAL: 'urban', RoadType.TOWN_PRIVATE: 'urban', RoadType.TOWN_LOCAL: 'urban',
}

#: change:lanes values that forbid moving to the lane on the left / right.
_NO_LEFT = {'no', 'not_left', 'only_right'}
_NO_RIGHT = {'no', 'not_right', 'only_left'}


def has_no_markings(tags: Dict[str, str]) -> bool:
    """True if the way is tagged as unmarked."""
    return tags.get('lane_markings') == 'no'


def osm_area(tags: Optional[Dict[str, str]]) -> Optional[str]:
    """'urban' or 'rural' from implicit-zone tags such as source:maxspeed=SE:urban, else None."""
    for key in AREA_TAGS:
        value = (tags or {}).get(key, '').strip().lower()
        if ':' in value:
            area = ZONE_AREAS.get(value.split(':', 1)[1])
            if area:
                return area
    return None


def road_area(tags: Optional[Dict[str, str]], road_type: Optional[RoadType] = None) -> Optional[str]:
    """'urban' or 'rural' from OSM zone tags, else from the OpenDRIVE road type, else None (use speed)."""
    return osm_area(tags) or ROAD_TYPE_AREAS.get(road_type)


def centre_mark_type(tags: Dict[str, str], highway: str, lanes_per_side: int) -> RoadMarkType:
    """Centre line type of a two-way road from divider/overtaking tags, else by highway type."""
    divider = DIVIDER_MARK_TYPES.get(tags.get('divider', ''))
    if divider is not None:
        return divider
    no_fwd = 'no' in (tags.get('overtaking'), tags.get('overtaking:forward'))
    no_bwd = 'no' in (tags.get('overtaking'), tags.get('overtaking:backward'))
    # Centre lane lines run left to right of s; forward (right-side) traffic is on the right
    if no_fwd and no_bwd:
        return RoadMarkType.SOLID
    if no_fwd:
        return RoadMarkType.BROKEN_SOLID
    if no_bwd:
        return RoadMarkType.SOLID_BROKEN
    if highway in MARKED_CENTRE_HIGHWAYS or lanes_per_side >= 2:
        return RoadMarkType.BROKEN
    return RoadMarkType.NONE


def lane_change_mark_types(change_values: Optional[List[str]], lane_count: int) -> List[RoadMarkType]:
    """Mark types of the lines between lanes 1..n of one direction (n-1 entries, inner first).

    Each line is broken on the side lane changes may start from; combined types list the
    inner (centre-side) line first.
    """
    types = []
    for i in range(lane_count - 1):
        if change_values is None or i + 1 >= len(change_values):
            types.append(RoadMarkType.BROKEN)
            continue
        from_inner = change_values[i] not in _NO_RIGHT
        from_outer = change_values[i + 1] not in _NO_LEFT
        types.append(_two_sided_type(from_inner, from_outer))
    return types


def _two_sided_type(from_inner: bool, from_outer: bool) -> RoadMarkType:
    """Line type allowing crossing from the inner and/or outer side."""
    if from_inner and from_outer:
        return RoadMarkType.BROKEN
    if from_inner:
        return RoadMarkType.BROKEN_SOLID
    if from_outer:
        return RoadMarkType.SOLID_BROKEN
    return RoadMarkType.SOLID


def parse_change_lanes(tags: Dict[str, str], oneway: bool):
    """(forward, backward) per-lane change:lanes values, None where untagged."""
    def split(key):
        return [v.strip() for v in tags[key].split('|')] if key in tags else None
    forward = split('change:lanes:forward')
    if forward is None and oneway:
        forward = split('change:lanes')
    return forward, split('change:lanes:backward')


def apply_osm_road_marks(section: LaneSection, tags: Dict[str, str], highway: str,
                         oneway: bool, speed_kmh: Optional[float],
                         profile: CountryProfile, road_type: Optional[RoadType] = None) -> None:
    """Replace the marks of every lane in section from OSM tags and the country profile."""
    area = road_area(tags, road_type)

    def marks(role: str, mark_type: Optional[RoadMarkType] = None):
        return [profile.new_mark(role, speed_kmh, mark_type, area)]

    lanes = {lane.id: lane for lane in section.lanes}
    if has_no_markings(tags):
        for lane in lanes.values():
            lane.road_marks = marks(ROLE_CENTER, RoadMarkType.NONE)
        return
    right_ids = sorted((i for i in lanes if i < 0), reverse=True)
    left_ids = sorted(i for i in lanes if i > 0)
    forward, backward = parse_change_lanes(tags, oneway)
    if 0 in lanes:
        if oneway or not (left_ids and right_ids):
            lanes[0].road_marks = marks(ROLE_EDGE)
        else:
            centre = centre_mark_type(tags, highway, min(len(left_ids), len(right_ids)))
            lanes[0].road_marks = marks(ROLE_CENTER, centre)
    # A reverse oneway has its lanes on the left, still in travel direction order
    for ids, values in ((right_ids, forward), (left_ids, backward if right_ids else forward)):
        between = lane_change_mark_types(values, len(ids))
        for lane_id, mark_type in zip(ids, between):
            lanes[lane_id].road_marks = marks(ROLE_LANE, mark_type)
        if ids:
            lanes[ids[-1]].road_marks = marks(ROLE_EDGE)
