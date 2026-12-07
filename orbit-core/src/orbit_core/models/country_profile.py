"""
Country profiles: national defaults for road-mark dash patterns, widths and edge-line types.

Profiles are JSON files named <country_code>.json in the package's countries/ directory
or in ~/.orbit/countries/ (user files override package files). Each mark role holds an
ordered list of bands; the first matching band applies. A band with an "area" ("urban" or
"rural") matches on area when the road's area is known; otherwise bands match when
max_speed is at least the road speed, and max_speed null matches any speed.
"""

import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .lane import Lane, LaneType, RoadMark
from .lane_section import LaneSection
from .polyline import RoadMarkType

logger = logging.getLogger(__name__)

APP_COUNTRIES_PATH = Path(__file__).parent.parent / "countries"
USER_COUNTRIES_PATH = Path.home() / ".orbit" / "countries"
GENERIC_PROFILE_ID = "generic"

#: Mark roles: centre line (lane 0), line between lanes, outer edge line, warning line.
ROLE_CENTER = "center"
ROLE_LANE = "lane"
ROLE_EDGE = "edge"
ROLE_WARNING = "warning"

#: Lane types between the edge lines; lines between them are lane lines.
CARRIAGEWAY_LANE_TYPES = {
    LaneType.DRIVING, LaneType.BIDIRECTIONAL, LaneType.ENTRY, LaneType.EXIT,
    LaneType.ON_RAMP, LaneType.OFF_RAMP, LaneType.CONNECTING_RAMP, LaneType.SLIP_LANE,
    LaneType.BUS, LaneType.TAXI, LaneType.HOV,
}

#: Mark types whose components include a broken line, so dash lengths apply.
BROKEN_MARK_TYPES = {
    RoadMarkType.BROKEN, RoadMarkType.SOLID_BROKEN,
    RoadMarkType.BROKEN_SOLID, RoadMarkType.BROKEN_BROKEN,
}


@dataclass(frozen=True)
class MarkSpec:
    """Defaults for one mark role in one speed band; None fields are not specified."""
    max_speed: Optional[float] = None
    mark_type: Optional[RoadMarkType] = None
    length: Optional[float] = None
    space: Optional[float] = None
    width: Optional[float] = None
    area: Optional[str] = None

    @classmethod
    def from_dict(cls, data: dict) -> 'MarkSpec':
        """Parse one band; 'type' uses OpenDRIVE names (e.g. 'broken')."""
        mark_type = RoadMarkType(data['type']) if data.get('type') else None
        return cls(max_speed=data.get('max_speed'), mark_type=mark_type,
                   length=data.get('length'), space=data.get('space'), width=data.get('width'),
                   area=data.get('area'))

    def matches(self, speed_kmh: Optional[float], area: Optional[str] = None) -> bool:
        """True if this band covers the area (when both are known), else the speed.

        Unknown speed only matches the catch-all band.
        """
        if area and self.area:
            return area == self.area
        if self.max_speed is None:
            return True
        return speed_kmh is not None and speed_kmh <= self.max_speed


@dataclass
class CountryProfile:
    """Road-mark defaults for one country."""
    profile_id: str
    country_code: str = ""
    name: str = ""
    source: str = ""
    road_marks: Dict[str, List[MarkSpec]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, profile_id: str, data: dict) -> 'CountryProfile':
        """Build a profile from parsed JSON."""
        bands = {role: [MarkSpec.from_dict(b) for b in specs]
                 for role, specs in data.get('road_marks', {}).items()}
        return cls(profile_id=profile_id, country_code=data.get('country_code', ''),
                   name=data.get('name', ''), source=data.get('source', ''), road_marks=bands)

    def mark_spec(self, role: str, speed_kmh: Optional[float], area: Optional[str] = None) -> MarkSpec:
        """The first band of role matching the area/speed, or an empty spec."""
        for spec in self.road_marks.get(role, []):
            if spec.matches(speed_kmh, area):
                return spec
        return MarkSpec()

    def dash_pattern(self, role: str, speed_kmh: Optional[float], mark_type: RoadMarkType,
                     area: Optional[str] = None) -> Optional[Tuple[float, float]]:
        """(length, gap) for a broken mark_type, or None if dashes don't apply or aren't set."""
        spec = self.mark_spec(role, speed_kmh, area)
        if mark_type in BROKEN_MARK_TYPES and spec.length and spec.space:
            return spec.length, spec.space
        return None

    def apply_defaults(self, mark: RoadMark, role: str, speed_kmh: Optional[float],
                       area: Optional[str] = None) -> None:
        """Fill unset dash lengths of a broken mark; explicit values are kept."""
        pattern = self.dash_pattern(role, speed_kmh, mark.mark_type, area)
        if pattern and mark.line_length is None:
            mark.line_length, mark.line_space = pattern

    def new_mark(self, role: str, speed_kmh: Optional[float],
                 mark_type: Optional[RoadMarkType] = None, area: Optional[str] = None) -> RoadMark:
        """A mark of mark_type (or the profile's type for role) with the profile's width and dashes."""
        spec = self.mark_spec(role, speed_kmh, area)
        mark = RoadMark(mark_type or spec.mark_type or RoadMarkType.SOLID)
        if spec.width:
            mark.width = spec.width
        self.apply_defaults(mark, role, speed_kmh, area)
        return mark


def carriageway_lanes(section: LaneSection) -> List[Lane]:
    """Lane 0 and the lanes vehicles drive in, i.e. those between the edge lines."""
    return [lane for lane in section.lanes if lane.id == 0 or lane.lane_type in CARRIAGEWAY_LANE_TYPES]


def mark_role(lane: Lane, section: LaneSection) -> str:
    """Role of the mark on lane's outer border.

    Centre for lane 0 of a two-sided road; edge for lane 0 of a one-sided road, the outermost
    carriageway lane on each side and lanes outside the carriageway; lane otherwise.
    """
    carriageway = [other for other in carriageway_lanes(section) if other.id != 0]
    if lane.id == 0:
        two_sided = {other.id > 0 for other in carriageway} == {True, False}
        return ROLE_CENTER if two_sided else ROLE_EDGE
    if lane.lane_type not in CARRIAGEWAY_LANE_TYPES:
        return ROLE_EDGE
    outermost = max((o.id for o in carriageway if o.id * lane.id > 0), key=abs, default=lane.id)
    return ROLE_EDGE if lane.id == outermost else ROLE_LANE


def _profile_path(profile_id: str) -> Optional[Path]:
    """User file first, then package file."""
    for base in (USER_COUNTRIES_PATH, APP_COUNTRIES_PATH):
        path = base / f"{profile_id}.json"
        if path.is_file():
            return path
    return None


def _load_profile(profile_id: str) -> Optional[CountryProfile]:
    """Load one profile file, or None if missing or invalid."""
    path = _profile_path(profile_id)
    if path is None:
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return CountryProfile.from_dict(profile_id, json.load(f))
    except (OSError, ValueError, KeyError) as e:
        logger.error(f"Failed to load country profile {path}: {e}")
        return None


@lru_cache(maxsize=None)
def get_country_profile(country_code: Optional[str]) -> CountryProfile:
    """Profile for an ISO 3166-1 code, falling back to the generic profile."""
    code = (country_code or "").strip().lower()
    profile = (_load_profile(code) if code else None) or _load_profile(GENERIC_PROFILE_ID)
    return profile or CountryProfile(profile_id=GENERIC_PROFILE_ID)
