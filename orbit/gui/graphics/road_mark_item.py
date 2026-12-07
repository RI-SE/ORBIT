"""
Road mark graphics for ORBIT.

Draws a lane's road mark as it will be exported: real colour, real-world
line width and dash length, and double lines for the compound types.
"""

from typing import Dict, List, Sequence, Tuple

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainterPath, QPen
from PyQt6.QtWidgets import QGraphicsPathItem, QGraphicsScene

from orbit_core.export.road_marks import mark_line_layout
from orbit_core.models import Lane, RoadMarkType
from orbit_core.utils.geometry import calculate_offset_polyline

#: Above lane fills (0.5) and polylines (1-2) so the exported mark is what is seen.
ROAD_MARK_Z = 2.5

#: Broken line pattern in metres (line, gap) for lanes without their own dash lengths.
#: OpenDRIVE leaves this to the consumer when no <type><line> is written.
DEFAULT_DASH_M = (3.0, 3.0)
BOTTS_DOT_SPACING_M = 1.5
#: Keeps marks visible on coarse imagery where 12 cm is under a pixel.
MIN_WIDTH_PX = 1.5

MARK_COLORS: Dict[str, QColor] = {
    'standard': QColor(255, 255, 255),
    'white': QColor(255, 255, 255),
    'yellow': QColor(255, 210, 0),
    'blue': QColor(40, 110, 255),
    'green': QColor(40, 200, 80),
    'red': QColor(230, 40, 40),
    'orange': QColor(255, 140, 0),
}
GRASS_COLOR = QColor(60, 160, 60)
CURB_COLOR = QColor(150, 150, 150)

def create_road_mark_items(
    edge_px: Sequence[Tuple[float, float]], lane: Lane, m_per_px: float
) -> List[QGraphicsPathItem]:
    """Draw the lane's road mark along edge_px, which must run in the s direction."""
    mark_type = lane.road_mark_type
    if mark_type == RoadMarkType.NONE or len(edge_px) < 2 or m_per_px <= 0:
        return []
    width_px = max(lane.road_mark_width / m_per_px, MIN_WIDTH_PX)
    if mark_type == RoadMarkType.GRASS:
        return [_path_item(edge_px, _solid_pen(GRASS_COLOR, width_px * 4))]
    if mark_type == RoadMarkType.CURB:
        return [_path_item(edge_px, _solid_pen(CURB_COLOR, width_px * 2))]
    color = MARK_COLORS.get(lane.road_mark_color, MARK_COLORS['white'])
    if mark_type == RoadMarkType.BOTTS_DOTS:
        return [_path_item(edge_px, _dotted_pen(color, width_px * 2, m_per_px))]
    dash_m = _dash_pattern_m(lane)
    # Double lines sit one line width either side of the edge; +t (left) is -px offset
    return [
        _path_item(_offset_edge(edge_px, -side * width_px),
                   _line_pen(style, color, width_px, m_per_px, dash_m))
        for style, side in mark_line_layout(mark_type, lane.id)
    ]


def _dash_pattern_m(lane: Lane) -> Tuple[float, float]:
    """The lane's (dash, gap) in metres, or the display default when not set."""
    if lane.road_mark_line_length and lane.road_mark_line_space:
        return lane.road_mark_line_length, lane.road_mark_line_space
    return DEFAULT_DASH_M


def _offset_edge(edge_px: Sequence[Tuple[float, float]], offset: float) -> Sequence[Tuple[float, float]]:
    """Shift the edge sideways in pixels (isotropic approximation, fine for display)."""
    if offset == 0.0:
        return edge_px
    return calculate_offset_polyline(list(edge_px), offset, closed=False)


def _line_pen(style: str, color: QColor, width_px: float, m_per_px: float,
              dash_m: Tuple[float, float]) -> QPen:
    """Solid or broken pen sized in scene pixels so it zooms with the image."""
    if style == 'S':
        return _solid_pen(color, width_px)
    pen = _solid_pen(color, width_px)
    line_m, gap_m = dash_m
    # Qt dash lengths are in units of pen width
    pen.setDashPattern([line_m / m_per_px / width_px, gap_m / m_per_px / width_px])
    return pen


def _dotted_pen(color: QColor, width_px: float, m_per_px: float) -> QPen:
    """Round dots spaced like raised pavement markers."""
    pen = _solid_pen(color, width_px)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setDashPattern([0.01, BOTTS_DOT_SPACING_M / m_per_px / width_px])
    return pen


def _solid_pen(color: QColor, width_px: float) -> QPen:
    """Non-cosmetic flat-capped pen, so width is in scene pixels."""
    pen = QPen(color, width_px)
    pen.setCosmetic(False)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    return pen


def _path_item(points: Sequence[Tuple[float, float]], pen: QPen) -> QGraphicsPathItem:
    """Open path item through points at road mark z-level."""
    path = QPainterPath(QPointF(*points[0]))
    for x, y in points[1:]:
        path.lineTo(x, y)
    item = QGraphicsPathItem(path)
    item.setPen(pen)
    item.setZValue(ROAD_MARK_Z)
    item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
    return item


#: (lane, outer edge in px, m/px) for one drawn lane edge.
MarkEdge = Tuple[Lane, List[Tuple[float, float]], float]


def outer_edge_of_lane_polygon(polygon: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Outer edge of a lane polygon built as inner + reversed(outer) with equal halves."""
    half = len(polygon) // 2
    return list(reversed(polygon[half:])) if half else []


class RoadMarkLayer:
    """Road mark items for one road, redrawn from cached lane edges when toggled."""

    def __init__(self, scene: QGraphicsScene, visible: bool = False) -> None:
        self.scene = scene
        self.visible = visible
        self.edges: List[MarkEdge] = []
        self.items: List[QGraphicsPathItem] = []

    def update(self, edges: List[MarkEdge]) -> None:
        """Replace the cached edges and redraw."""
        self.edges = edges
        self.redraw()

    def set_visible(self, visible: bool) -> None:
        """Show or hide the marks."""
        self.visible = visible
        self.redraw()

    def redraw(self) -> None:
        """Rebuild all mark items from the cached edges."""
        self.clear()
        if not self.visible or not self.edges:
            return
        for lane, edge, m_per_px in self.edges:
            for item in create_road_mark_items(edge, lane, m_per_px):
                self.scene.addItem(item)
                self.items.append(item)

    def clear(self) -> None:
        """Remove mark items from the scene."""
        for item in self.items:
            if item.scene() == self.scene:
                self.scene.removeItem(item)
        self.items.clear()
