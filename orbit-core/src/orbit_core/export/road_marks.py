"""
Road mark resolution and consistency checks for OpenDRIVE export.

A road mark can be stored both on a boundary polyline and on the Lane object
(a historical split, see dev_plans/development.md). These helpers apply the
exporter's priority rule in one place so the GUI and validator show exactly
what is written.
"""

from typing import Dict, List, Optional

from orbit_core.models import Lane, Project, Road, RoadMarkType
from orbit_core.models.polyline import LineType

from .lane_analyzer import BoundaryInfo, LaneAnalyzer

#: Types that have no OpenDRIVE equivalent and are written as 'solid'.
LOSSY_MARK_TYPES = frozenset({RoadMarkType.CUSTOM, RoadMarkType.EDGE})


def effective_lane_mark(lane: Lane, boundary_info: Optional[BoundaryInfo]) -> RoadMarkType:
    """Road mark type the exporter writes for a lane: boundary polyline wins over lane."""
    if boundary_info and boundary_info.polyline:
        return boundary_info.polyline.road_mark_type
    return lane.road_mark_type


def boundary_map_for_road(analyzer: LaneAnalyzer, road: Road) -> Dict[int, BoundaryInfo]:
    """Map lane id -> assigned boundary, using the same analysis as the exporter."""
    boundary_infos, _ = analyzer.analyze_road(road)
    return {b.lane_id: b for b in boundary_infos if b.lane_id is not None}


def validate_road_marks(project: Project, analyzer: LaneAnalyzer) -> List[str]:
    """Report road marks that are ambiguous or altered on export."""
    warnings: List[str] = []
    for road in project.roads:
        if not road.lane_sections:
            continue
        boundary_map = boundary_map_for_road(analyzer, road)
        centerline = project.get_polyline(road.centerline_id) if road.centerline_id else None
        warnings.extend(_check_road(road, boundary_map, centerline))
    return warnings


def _check_road(road: Road, boundary_map: Dict[int, BoundaryInfo], centerline) -> List[str]:
    """Check every lane of one road for mark mismatches and lossy types."""
    warnings: List[str] = []
    label = f"Road '{road.name}'"
    for section in road.lane_sections:
        for lane in section.lanes:
            where = f"{label} section {section.section_number} lane {lane.id}"
            if lane.id == 0:
                mark = lane.road_mark_type
                if (centerline is not None and centerline.line_type == LineType.CENTERLINE
                        and centerline.road_mark_type != mark):
                    warnings.append(
                        f"{where}: centerline polyline says '{centerline.road_mark_type.value}' "
                        f"but center lane '{mark.value}' is exported"
                    )
            else:
                boundary_info = boundary_map.get(lane.id)
                mark = effective_lane_mark(lane, boundary_info)
                if boundary_info and boundary_info.polyline.road_mark_type != lane.road_mark_type:
                    warnings.append(
                        f"{where}: boundary polyline '{mark.value}' overrides "
                        f"lane '{lane.road_mark_type.value}'"
                    )
            if mark in LOSSY_MARK_TYPES:
                warnings.append(f"{where}: '{mark.value}' is exported as 'solid'")
    return warnings
