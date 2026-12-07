"""
Road marks: shared line layout, OpenDRIVE <roadMark> writing, checks and migration.

The Lane is the only place a road mark is stored. Older projects also stored a
type on boundary polylines, which overrode the lane on export; on load that type
is copied to the lane (see migrate_polyline_road_marks).
"""

from typing import Dict, List, Tuple

from lxml import etree

from orbit_core.models import Lane, LaneType, Project, RoadMarkType

from .lane_analyzer import LaneAnalyzer

#: Center lane written for a road section that has no lane 0.
EXPORT_DEFAULT_CENTER_LANE = Lane(
    id=0, lane_type=LaneType.NONE, width=0.0, road_mark_type=RoadMarkType.SOLID,
    road_mark_color='standard', road_mark_width=0.13,
)

#: Types that have no OpenDRIVE equivalent and are written as 'solid'.
LOSSY_MARK_TYPES = frozenset({RoadMarkType.CUSTOM, RoadMarkType.EDGE})

#: Component lines per type, 'S' solid or 'B' broken, listed inside to outside
#: (centre lane: left to right), as OpenDRIVE's e_roadMarkType defines them.
MARK_LINES: Dict[RoadMarkType, str] = {
    RoadMarkType.SOLID: 'S',
    RoadMarkType.EDGE: 'S',
    RoadMarkType.CUSTOM: 'S',
    RoadMarkType.BROKEN: 'B',
    RoadMarkType.SOLID_SOLID: 'SS',
    RoadMarkType.SOLID_BROKEN: 'SB',
    RoadMarkType.BROKEN_SOLID: 'BS',
    RoadMarkType.BROKEN_BROKEN: 'BB',
}


def mark_line_layout(mark_type: RoadMarkType, lane_id: int) -> List[Tuple[str, int]]:
    """Component lines as (style, t side): side +1 is left of the s direction, -1 right, 0 on the border.

    "Inside" is toward the centre lane, so it is the left side for right lanes and
    the centre lane (whose order is left to right), and the right side for left lanes.
    """
    styles = MARK_LINES.get(mark_type, '')
    if len(styles) < 2:
        return [(style, 0) for style in styles]
    first_side = -1 if lane_id > 0 else 1
    return [(styles[0], first_side), (styles[1], -first_side)]


def add_road_mark_element(parent: etree.Element, lane: Lane, lane_change: str) -> etree.Element:
    """Append the lane's <roadMark>, with a <type><line> pattern when dash lengths are set."""
    road_mark = etree.SubElement(parent, 'roadMark')
    road_mark.set('sOffset', '0.0')
    road_mark.set('type', convert_road_mark_type(lane.road_mark_type))
    road_mark.set('weight', lane.road_mark_weight)
    road_mark.set('color', lane.road_mark_color)
    road_mark.set('width', f'{lane.road_mark_width:.6g}')
    road_mark.set('laneChange', lane_change)
    if _has_dash_pattern(lane):
        _add_type_element(road_mark, lane)
    return road_mark


def _has_dash_pattern(lane: Lane) -> bool:
    """Whether a <type> is needed: dash lengths set and the type has a broken line."""
    return (lane.road_mark_line_length is not None and lane.road_mark_line_space is not None
            and 'B' in MARK_LINES.get(lane.road_mark_type, ''))


def _add_type_element(road_mark: etree.Element, lane: Lane) -> None:
    """Write each component line; double lines sit one line width either side of the border.

    Assumption: tOffset follows the road's t axis (positive left); the spec does not say.
    """
    layout = mark_line_layout(lane.road_mark_type, lane.id)
    width = lane.road_mark_width
    type_elem = etree.SubElement(road_mark, 'type')
    type_elem.set('name', convert_road_mark_type(lane.road_mark_type))
    type_elem.set('width', f'{width * (3 if len(layout) > 1 else 1):.6g}')
    for style, side in layout:
        line = etree.SubElement(type_elem, 'line')
        line.set('length', f'{lane.road_mark_line_length:.6g}')
        line.set('space', f'{lane.road_mark_line_space if style == "B" else 0.0:.6g}')
        line.set('tOffset', f'{side * width:.6g}')
        line.set('sOffset', '0.0')
        line.set('rule', 'none')
        line.set('width', f'{width:.6g}')


def convert_road_mark_type(road_mark_type: RoadMarkType) -> str:
    """OpenDRIVE e_roadMarkType keyword for an ORBIT mark type."""
    type_map = {
        RoadMarkType.NONE: 'none',
        RoadMarkType.SOLID: 'solid',
        RoadMarkType.BROKEN: 'broken',
        RoadMarkType.SOLID_SOLID: 'solid solid',
        RoadMarkType.SOLID_BROKEN: 'solid broken',
        RoadMarkType.BROKEN_SOLID: 'broken solid',
        RoadMarkType.BROKEN_BROKEN: 'broken broken',
        RoadMarkType.BOTTS_DOTS: 'botts dots',
        RoadMarkType.GRASS: 'grass',
        RoadMarkType.CURB: 'curb',
    }
    return type_map.get(road_mark_type, 'solid')  # CUSTOM, EDGE: see LOSSY_MARK_TYPES


def validate_road_marks(project: Project) -> List[str]:
    """Report road marks that are altered on export."""
    warnings: List[str] = []
    for road in project.roads:
        for section in road.lane_sections:
            for lane in section.lanes:
                if lane.road_mark_type in LOSSY_MARK_TYPES:
                    warnings.append(
                        f"Road '{road.name}' section {section.section_number} lane {lane.id}: "
                        f"'{lane.road_mark_type.value}' is exported as 'solid'"
                    )
    return warnings


def migrate_polyline_road_marks(project: Project, legacy_marks: Dict[str, RoadMarkType]) -> List[str]:
    """Copy old boundary-polyline mark types onto the lanes they used to override on export.

    Matching is the old exporter's: boundaries sorted by lateral offset, applied to
    that lane id in every section. Returns one note per changed (road, lane).
    """
    analyzer = LaneAnalyzer(project, project.right_hand_traffic)
    notes: List[str] = []
    for road in project.roads:
        if not any(pid in legacy_marks for pid in road.polyline_ids):
            continue
        boundary_infos, _ = analyzer.analyze_road(road)
        for info in boundary_infos:
            mark = legacy_marks.get(info.polyline_id)
            if info.lane_id is None or mark is None:
                continue
            changed = [lane for section in road.lane_sections for lane in section.lanes
                       if lane.id == info.lane_id and lane.road_mark_type != mark]
            for lane in changed:
                old = lane.road_mark_type
                lane.road_mark_type = mark
            if changed:
                notes.append(f"Road '{road.name}' lane {info.lane_id}: '{old.value}' -> "
                             f"'{mark.value}' (from its boundary polyline)")
    return notes
