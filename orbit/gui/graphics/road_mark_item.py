"""
Road mark graphics for ORBIT.

Draws a lane's road mark as it will be exported: real colour, real-world
line width and dash length, and double lines for the compound types.
"""

from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainterPath, QPen
from PyQt6.QtWidgets import QGraphicsPathItem, QGraphicsScene

from orbit_core.models import Lane, RoadMarkType
from orbit_core.utils.geometry import calculate_offset_polyline

#: Above lane fills (0.5) and polylines (1-2) so the exported mark is what is seen.
ROAD_MARK_Z = 2.5

#: Broken line pattern in metres (line, gap). OpenDRIVE leaves this to the consumer
#: unless a <type><line> is given; 3+3 is closer to typical Swedish markings than 3+9.
BROKEN_DASH_M = (3.0, 3.0)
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

#: Line styles per type: 'S' solid, 'B' broken. Compound types list lines left to right
#: in the direction of s (assumption: matches OpenDRIVE's left/right reading).
LINE_STYLES: Dict[RoadMarkType, str] = {
    RoadMarkType.SOLID: 'S',
    RoadMarkType.EDGE: 'S',
    RoadMarkType.CUSTOM: 'S',
    RoadMarkType.BROKEN: 'B',
    RoadMarkType.SOLID_SOLID: 'SS',
    RoadMarkType.SOLID_BROKEN: 'SB',
    RoadMarkType.BROKEN_SOLID: 'BS',
    RoadMarkType.BROKEN_BROKEN: 'BB',
}


def create_road_mark_items(
    edge_px: Sequence[Tuple[float, float]], lane: Lane, mark_type: RoadMarkType,
    m_per_px: float
) -> List[QGraphicsPathItem]:
    """Build path items drawing mark_type along edge_px with the lane's colour and width."""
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
    styles = LINE_STYLES.get(mark_type, 'S')
    return [
        _path_item(_offset_edge(edge_px, offset), _line_pen(style, color, width_px, m_per_px))
        for style, offset in zip(styles, _line_offsets(len(styles), width_px))
    ]


def _line_offsets(count: int, width_px: float) -> List[float]:
    """Lateral offsets for 1 or 2 parallel lines; negative is left of s direction."""
    if count == 1:
        return [0.0]
    return [-width_px, width_px]  # one line width of gap between the two lines


def _offset_edge(edge_px: Sequence[Tuple[float, float]], offset: float) -> Sequence[Tuple[float, float]]:
    """Shift the edge sideways in pixels (isotropic approximation, fine for display)."""
    if offset == 0.0:
        return edge_px
    return calculate_offset_polyline(list(edge_px), offset, closed=False)


def _line_pen(style: str, color: QColor, width_px: float, m_per_px: float) -> QPen:
    """Solid or broken pen sized in scene pixels so it zooms with the image."""
    if style == 'S':
        return _solid_pen(color, width_px)
    pen = _solid_pen(color, width_px)
    line_m, gap_m = BROKEN_DASH_M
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

    def __init__(self, scene: QGraphicsScene, visible: bool = False,
                 resolver_factory: Optional[Callable[[], Callable[[Lane], RoadMarkType]]] = None) -> None:
        """resolver_factory builds the lane -> exported mark function, only when drawing."""
        self.scene = scene
        self.visible = visible
        self.resolver_factory = resolver_factory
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
        resolve = self.resolver_factory() if self.resolver_factory else (lambda lane: lane.road_mark_type)
        for lane, edge, m_per_px in self.edges:
            for item in create_road_mark_items(edge, lane, resolve(lane), m_per_px):
                self.scene.addItem(item)
                self.items.append(item)

    def clear(self) -> None:
        """Remove mark items from the scene."""
        for item in self.items:
            if item.scene() == self.scene:
                self.scene.removeItem(item)
        self.items.clear()
