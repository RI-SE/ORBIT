"""
Road marks: shared line layout, OpenDRIVE <roadMark> writing, checks and migration.

The Lane is the only place a road mark is stored. Older projects also stored a
type on boundary polylines, which overrode the lane on export; on load that type
is copied to the lane (see migrate_polyline_road_marks).
"""

from typing import Dict, List, Tuple

from lxml import etree

from orbit_core.models import Lane, LaneType, Project, RoadMark, RoadMarkType

from .lane_analyzer import LaneAnalyzer

#: Center lane written for a road section that has no lane 0.
EXPORT_DEFAULT_CENTER_LANE = Lane(
    id=0, lane_type=LaneType.NONE, width=0.0,
    road_marks=[RoadMark(RoadMarkType.SOLID, color='standard', width=0.13)],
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


def add_road_mark_elements(parent: etree.Element, lane: Lane, default_lane_change: str) -> None:
    """Append one <roadMark> per lane mark, in s order, each with a <type><line> when dashes are set."""
    for mark in sorted(lane.road_marks, key=lambda m: m.s_offset):
        road_mark = etree.SubElement(parent, 'roadMark')
        road_mark.set('sOffset', f'{mark.s_offset:.6g}')
        road_mark.set('type', convert_road_mark_type(mark.mark_type))
        road_mark.set('weight', mark.weight)
        road_mark.set('color', mark.color)
        road_mark.set('width', f'{mark.width:.6g}')
        road_mark.set('laneChange', mark.lane_change or default_lane_change)
        if _has_dash_pattern(mark):
            _add_type_element(road_mark, mark, lane.id)


def _has_dash_pattern(mark: RoadMark) -> bool:
    """Whether a <type> is needed: dash lengths set and the type has a broken line."""
    return (mark.line_length is not None and mark.line_space is not None
            and 'B' in MARK_LINES.get(mark.mark_type, ''))


def _add_type_element(road_mark: etree.Element, mark: RoadMark, lane_id: int) -> None:
    """Write each component line; double lines sit one line width either side of the border.

    Assumption: tOffset follows the road's t axis (positive left); the spec does not say.
    """
    layout = mark_line_layout(mark.mark_type, lane_id)
    type_elem = etree.SubElement(road_mark, 'type')
    type_elem.set('name', convert_road_mark_type(mark.mark_type))
    type_elem.set('width', f'{mark.width * (3 if len(layout) > 1 else 1):.6g}')
    for style, side in layout:
        line = etree.SubElement(type_elem, 'line')
        line.set('length', f'{mark.line_length:.6g}')
        line.set('space', f'{mark.line_space if style == "B" else 0.0:.6g}')
        line.set('tOffset', f'{side * mark.width:.6g}')
        line.set('sOffset', '0.0')
        line.set('rule', 'none')
        line.set('width', f'{mark.width:.6g}')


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
                warnings.extend(
                    f"Road '{road.name}' section {section.section_number} lane {lane.id} "
                    f"(s={mark.s_offset:g} m): '{mark.mark_type.value}' is exported as 'solid'"
                    for mark in lane.road_marks if mark.mark_type in LOSSY_MARK_TYPES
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
