"""
Update road marks of existing roads from the country profile.

Fill mode only sets unset dash lengths of broken marks. Rebuild mode re-derives mark types,
widths and dashes the way the OSM import does, from the road's OSM tags or, when it has
none, from its road type and lane layout.
"""

import re
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Optional

from orbit_core.importers.osm_mappings import is_oneway
from orbit_core.importers.osm_road_marks import apply_osm_road_marks, road_area
from orbit_core.models.country_profile import CountryProfile, carriageway_lanes, mark_role
from orbit_core.models.project import Project
from orbit_core.models.road import Road, RoadType

#: Stand-in OSM highway for roads without tags, so the OSM centre-line rules apply.
ROAD_TYPE_PSEUDO_HIGHWAY: Dict[RoadType, str] = {
    RoadType.MOTORWAY: 'motorway',
    RoadType.RURAL: 'secondary',
    RoadType.TOWN_EXPRESSWAY: 'primary',
    RoadType.TOWN_ARTERIAL: 'primary',
    RoadType.TOWN_COLLECTOR: 'tertiary',
}
DEFAULT_PSEUDO_HIGHWAY = 'residential'
#: Way id in names of segments split by older OSM imports, e.g. "Main St [OSM 123] (seg 1/2)".
_OSM_NAME_ID = re.compile(r'\[OSM (\d+)\]')


@dataclass
class MarkUpdateResult:
    """What an update changed."""
    roads: int = 0
    marks: int = 0
    skipped_lanes: int = 0

    def add(self, other: 'MarkUpdateResult') -> None:
        """Accumulate another road's result."""
        self.roads += other.roads
        self.marks += other.marks
        self.skipped_lanes += other.skipped_lanes


def recover_osm_tags(road: Road, project: Project) -> Optional[Dict[str, str]]:
    """The road's OSM tags, or those of another road from the same OSM way (by id or name)."""
    if road.osm_tags:
        return road.osm_tags
    way_id = road.osm_way_id
    if way_id is None:
        match = _OSM_NAME_ID.search(road.name or '')
        way_id = int(match.group(1)) if match else None
    if way_id is None:
        return None
    return next((other.osm_tags for other in project.roads
                 if other.osm_way_id == way_id and other.osm_tags), None)


def update_road_marks(road: Road, profile: CountryProfile, rebuild: bool,
                      tags: Optional[Dict[str, str]] = None) -> MarkUpdateResult:
    """Update the road's marks in place; connecting roads are only filled, never rebuilt."""
    before = [[_marks_data(lane) for lane in s.lanes] for s in road.lane_sections]
    skipped = 0
    for section in road.lane_sections:
        if rebuild and not road.is_connecting_road:
            skipped += _rebuild_section(road, section, profile, tags)
        else:
            _fill_section(road, section, profile, tags)
    after = [[_marks_data(lane) for lane in s.lanes] for s in road.lane_sections]
    changed = sum(old != new for old_s, new_s in zip(before, after) for old, new in zip(old_s, new_s))
    return MarkUpdateResult(roads=int(changed > 0), marks=changed, skipped_lanes=skipped)


def update_project_road_marks(project: Project, profile: CountryProfile, rebuild: bool,
                              roads: Iterable[Road]) -> MarkUpdateResult:
    """Update roads in place and sum the results."""
    total = MarkUpdateResult()
    for road in roads:
        total.add(update_road_marks(road, profile, rebuild, recover_osm_tags(road, project)))
    return total


def _marks_data(lane) -> List[dict]:
    return [mark.to_dict() for mark in lane.road_marks]


def _fill_section(road: Road, section, profile: CountryProfile, tags) -> None:
    """Fill unset dash lengths of every broken mark."""
    area = road_area(tags, road.road_type)
    for lane in section.lanes:
        role = mark_role(lane, section)
        for mark in lane.road_marks:
            profile.apply_defaults(mark, role, road.speed_limit, area)


def _rebuild_section(road: Road, section, profile: CountryProfile, tags) -> int:
    """Re-derive carriageway marks like the OSM import; lanes with several marks are kept.

    Lanes outside the carriageway (sidewalks, shoulders, ...) are left alone. Returns kept count.
    """
    carriageway = carriageway_lanes(section)
    kept = {lane.id: deepcopy(lane.road_marks) for lane in carriageway if len(lane.road_marks) > 1}
    tags = tags or {}
    highway = tags.get('highway') or ROAD_TYPE_PSEUDO_HIGHWAY.get(road.road_type, DEFAULT_PSEUDO_HIGHWAY)
    sides = {lane.id > 0 for lane in carriageway if lane.id != 0}
    oneway = is_oneway(tags) if tags else len(sides) < 2
    # The lanes are shared with section, so marks set on the view land on the road
    view = replace(section, lanes=carriageway)
    apply_osm_road_marks(view, tags, highway, oneway, road.speed_limit, profile, road.road_type)
    for lane in carriageway:
        if lane.id in kept:
            lane.road_marks = kept[lane.id]
    return len(kept)
