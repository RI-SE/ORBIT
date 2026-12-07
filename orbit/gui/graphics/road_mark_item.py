"""
Road mark graphics for ORBIT.

Draws a lane's road mark as it will be exported: real colour, real-world
line width and dash length, and double lines for the compound types.
"""

from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainterPath, QPen
from PyQt6.QtWidgets import QGraphicsPathItem, QGraphicsScene

from orbit_core.export.road_marks import mark_line_layout
from orbit_core.models import Lane, RoadMark, RoadMarkType
from orbit_core.utils.geometry import calculate_offset_polyline, cumulative_lengths, slice_polyline_by_s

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
    edge_px: Sequence[Tuple[float, float]], lane: Lane, m_per_px: float,
    s_m: Optional[Sequence[float]] = None,
) -> List[QGraphicsPathItem]:
    """Draw each of the lane's marks over its s range along edge_px (which runs in the s direction).

    s_m gives each edge point's distance from the section start in metres; without it
    the edge's own length is used.
    """
    if len(edge_px) < 2 or m_per_px <= 0:
        return []
    if s_m is None:
        s_m = [length * m_per_px for length in cumulative_lengths(list(edge_px))]
    marks = sorted(lane.road_marks, key=lambda m: m.s_offset)
    ends = [m.s_offset for m in marks[1:]] + [max(s_m[-1], marks[-1].s_offset)]
    items: List[QGraphicsPathItem] = []
    for mark, end in zip(marks, ends):
        piece = slice_polyline_by_s(list(edge_px), list(s_m), mark.s_offset, end)
        items.extend(_mark_items(piece, mark, lane.id, m_per_px))
    return items


def _mark_items(
    edge_px: Sequence[Tuple[float, float]], mark: RoadMark, lane_id: int, m_per_px: float
) -> List[QGraphicsPathItem]:
    """Path items for one mark along one stretch of edge."""
    mark_type = mark.mark_type
    if mark_type == RoadMarkType.NONE or len(edge_px) < 2:
        return []
    width_px = max(mark.width / m_per_px, MIN_WIDTH_PX)
    if mark_type == RoadMarkType.GRASS:
        return [_path_item(edge_px, _solid_pen(GRASS_COLOR, width_px * 4))]
    if mark_type == RoadMarkType.CURB:
        return [_path_item(edge_px, _solid_pen(CURB_COLOR, width_px * 2))]
    color = MARK_COLORS.get(mark.color, MARK_COLORS['white'])
    if mark_type == RoadMarkType.BOTTS_DOTS:
        return [_path_item(edge_px, _dotted_pen(color, width_px * 2, m_per_px))]
    dash_m = _dash_pattern_m(mark)
    # Double lines sit one line width either side of the edge; +t (left) is -px offset
    return [
        _path_item(_offset_edge(edge_px, -side * width_px),
                   _line_pen(style, color, width_px, m_per_px, dash_m))
        for style, side in mark_line_layout(mark_type, lane_id)
    ]


def _dash_pattern_m(mark: RoadMark) -> Tuple[float, float]:
    """The mark's (dash, gap) in metres, or the display default when not set."""
    if mark.line_length and mark.line_space:
        return mark.line_length, mark.line_space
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


#: (lane, outer edge in px, m/px, s in metres per edge point or None) for one drawn lane edge.
MarkEdge = Tuple[Lane, List[Tuple[float, float]], float, Optional[List[float]]]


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
        for lane, edge, m_per_px, s_m in self.edges:
            for item in create_road_mark_items(edge, lane, m_per_px, s_m):
                self.scene.addItem(item)
                self.items.append(item)

    def clear(self) -> None:
        """Remove mark items from the scene."""
        for item in self.items:
            if item.scene() == self.scene:
                self.scene.removeItem(item)
        self.items.clear()
