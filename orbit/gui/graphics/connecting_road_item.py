"""
Connecting road graphics items for ORBIT.

Provides visual representation of connecting roads (junction paths) on the image view.
"""

import math
from typing import TYPE_CHECKING, List, Optional, Tuple

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QBrush, QColor, QPen, QPolygonF
from PyQt6.QtWidgets import QGraphicsScene

from orbit.gui.constants import DEFAULT_SCALE_M_PER_PX
from orbit_core.utils.geometry import calculate_directional_scale, cumulative_lengths
from orbit_core.utils.logging_config import get_logger

from .interactive_lane import InteractiveLanePolygon
from .road_mark_item import RoadMarkLayer, outer_edge_of_lane_polygon

logger = get_logger(__name__)

if TYPE_CHECKING:
    from orbit_core.models.road import Road

    from ..image_view import ImageView


class ConnectingRoadGraphicsItem:
    """Graphics representation of a connecting road centerline."""

    def __init__(self, connecting_road: 'Road', scene: QGraphicsScene) -> None:
        """
        Create graphics for a connecting road centerline.

        Args:
            connecting_road: Road object (connecting road with inline_path)
            scene: Graphics scene to add items to
        """
        self.connecting_road = connecting_road
        self.scene = scene
        self.line_items: List = []
        self.point_items: List = []
        self.arrow_items: List = []
        self.selected: bool = False
        self.selected_point_index: int = -1

        self.update_graphics()

    def update_graphics(self) -> None:
        """Update the graphics items based on connecting road data."""
        # Clear existing items
        for item in self.line_items + self.point_items + self.arrow_items:
            self.scene.removeItem(item)
        self.line_items.clear()
        self.point_items.clear()
        self.arrow_items.clear()

        if not self.connecting_road.inline_path or len(self.connecting_road.inline_path) < 1:
            return

        # Create pen for connecting road (purple - distinct from junction labels)
        color = QColor(150, 0, 150)  # Purple
        if self.selected:
            color = QColor(255, 255, 0)  # Yellow when selected

        width = 2 if self.selected else 1  # 1px default, 2px selected
        pen = QPen(color, width)
        pen.setStyle(Qt.PenStyle.SolidLine)

        # Use the stored path directly - it already contains sampled curve points
        # (20 points from Bezier/Hermite interpolation during junction analysis)
        points = self.connecting_road.inline_path

        # Draw lines between points
        for i in range(len(points) - 1):
            x1, y1 = points[i]
            x2, y2 = points[i + 1]
            line = self.scene.addLine(x1, y1, x2, y2, pen)
            line.setZValue(1)
            self.line_items.append(line)

        # Draw directional arrows
        if len(points) >= 2:
            self._draw_direction_arrows(points, pen)

        # Only draw points for polyline geometry (not for ParamPoly3D curves)
        # ParamPoly3D curves are read-only and don't show editable points
        if self.connecting_road.geometry_type == "polyline":
            point_brush = QBrush(color)

            for i, (x, y) in enumerate(points):
                radius = 5
                if i == self.selected_point_index:
                    radius = 7
                    point_brush = QBrush(QColor(255, 128, 0))  # Orange for selected point

                point = self.scene.addEllipse(
                    x - radius, y - radius, radius * 2, radius * 2,
                    pen, point_brush
                )
                point.setZValue(2)
                self.point_items.append(point)

                # Reset brush for next point
                if i == self.selected_point_index:
                    point_brush = QBrush(QColor(255, 255, 0) if self.selected else QColor(150, 0, 150))

    def _draw_direction_arrows(self, points: List[Tuple[float, float]], pen: QPen) -> None:
        """Draw direction arrows to show the positive direction."""
        # Arrow parameters
        arrow_size = 15  # Length of arrow head
        arrow_angle = 25  # Angle of arrow head in degrees

        # Color for arrows
        if self.selected:
            arrow_color = QColor(255, 255, 0)  # Yellow when selected
        else:
            arrow_color = QColor(150, 0, 150)  # Purple

        arrow_pen = QPen(arrow_color, 2)
        arrow_brush = QBrush(arrow_color)

        # Draw arrow at the end
        if len(points) >= 2:
            p1 = points[-2]
            p2 = points[-1]  # End point
            self._draw_arrow_at_point(p2, p1, arrow_size, arrow_angle, arrow_pen, arrow_brush)

            # Draw arrows at regular intervals (~200 pixels)
            total_length = 0.0
            segment_lengths = []
            for i in range(len(points) - 1):
                x1, y1 = points[i]
                x2, y2 = points[i + 1]
                seg_len = math.sqrt((x2 - x1)**2 + (y2 - y1)**2)
                segment_lengths.append(seg_len)
                total_length += seg_len

            # Place arrows every 200 pixels
            arrow_interval = 200.0
            if total_length > arrow_interval:
                num_intermediate_arrows = int(total_length / arrow_interval)
                for arrow_idx in range(1, num_intermediate_arrows + 1):
                    target_distance = arrow_idx * arrow_interval

                    # Find segment containing this distance
                    accumulated = 0.0
                    for i, seg_len in enumerate(segment_lengths):
                        if accumulated + seg_len >= target_distance:
                            # Interpolate within this segment
                            t = (target_distance - accumulated) / seg_len if seg_len > 0 else 0
                            x1, y1 = points[i]
                            x2, y2 = points[i + 1]
                            arrow_x = x1 + t * (x2 - x1)
                            arrow_y = y1 + t * (y2 - y1)
                            arrow_point = (arrow_x, arrow_y)
                            prev_point = (x1, y1)
                            self._draw_arrow_at_point(arrow_point, prev_point, arrow_size,
                                                     arrow_angle, arrow_pen, arrow_brush)
                            break
                        accumulated += seg_len

    def _draw_arrow_at_point(self, end_point: Tuple[float, float],
                            prev_point: Tuple[float, float],
                            arrow_size: float, arrow_angle: float,
                            arrow_pen: QPen, arrow_brush: QBrush) -> None:
        """Draw a single arrow at a specific point."""
        x2, y2 = end_point
        x1, y1 = prev_point

        # Calculate direction angle
        angle = math.atan2(y2 - y1, x2 - x1)

        # Calculate arrow head points
        angle1 = angle + math.radians(180 - arrow_angle)
        angle2 = angle + math.radians(180 + arrow_angle)

        arrow_p1_x = x2 + arrow_size * math.cos(angle1)
        arrow_p1_y = y2 + arrow_size * math.sin(angle1)
        arrow_p2_x = x2 + arrow_size * math.cos(angle2)
        arrow_p2_y = y2 + arrow_size * math.sin(angle2)

        # Create arrow polygon
        arrow_polygon = QPolygonF()
        arrow_polygon.append(QPointF(x2, y2))
        arrow_polygon.append(QPointF(arrow_p1_x, arrow_p1_y))
        arrow_polygon.append(QPointF(arrow_p2_x, arrow_p2_y))

        arrow_item = self.scene.addPolygon(arrow_polygon, arrow_pen, arrow_brush)
        arrow_item.setZValue(2)
        self.arrow_items.append(arrow_item)

    def get_point_at(self, pos: QPointF, tolerance: float = 10.0) -> int:
        """
        Check if a position is near a point in the connecting road path.

        Args:
            pos: Position to check
            tolerance: Distance tolerance in pixels

        Returns:
            Index of the point if found, -1 otherwise
        """
        if not self.connecting_road.inline_path:
            return -1
        for i, (x, y) in enumerate(self.connecting_road.inline_path):
            dx = pos.x() - x
            dy = pos.y() - y
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= tolerance:
                return i
        return -1

    def get_segment_at(self, pos: QPointF, tolerance: float = 10.0) -> int:
        """
        Check if a position is near a line segment.

        Args:
            pos: Position to check
            tolerance: Distance tolerance in pixels

        Returns:
            Index of the segment (0-based) if found, -1 otherwise
        """
        points = self.connecting_road.inline_path or []
        for i in range(len(points) - 1):
            x1, y1 = points[i]
            x2, y2 = points[i + 1]

            # Calculate distance from point to line segment
            px, py = pos.x(), pos.y()

            # Vector from p1 to p2
            dx = x2 - x1
            dy = y2 - y1
            length_sq = dx * dx + dy * dy

            if length_sq == 0:
                continue

            # Project point onto line
            t = max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / length_sq))
            proj_x = x1 + t * dx
            proj_y = y1 + t * dy

            # Distance from point to projection
            dist_dx = px - proj_x
            dist_dy = py - proj_y
            dist = (dist_dx * dist_dx + dist_dy * dist_dy) ** 0.5

            if dist <= tolerance:
                return i

        return -1

    def set_selected(self, selected: bool) -> None:
        """Set selection state."""
        self.selected = selected
        self.update_graphics()

    def remove(self) -> None:
        """Remove all graphics items from scene."""
        for item in self.line_items + self.point_items + self.arrow_items:
            if item.scene() == self.scene:
                self.scene.removeItem(item)
        self.line_items.clear()
        self.point_items.clear()
        self.arrow_items.clear()


class ConnectingRoadLanesGraphicsItem:
    """Graphics representation of lanes in a connecting road."""

    DEFAULT_SCALE = DEFAULT_SCALE_M_PER_PX

    def __init__(self, connecting_road: 'Road', scene: QGraphicsScene,
                 scale_factors: Optional[tuple] = None, parent_view: Optional['ImageView'] = None,
                 verbose: bool = False, show_road_marks: bool = False) -> None:
        """
        Create lane graphics for a connecting road.

        Args:
            connecting_road: Road object (connecting road with inline_path)
            scene: Graphics scene
            scale_factors: Tuple of (scale_x, scale_y) in m/px, or None for default
            parent_view: Parent ImageView for signaling (optional)
            verbose: Enable verbose debug output
            show_road_marks: Draw each lane's road mark on its outer edge
        """
        self.connecting_road = connecting_road
        self.scene = scene
        self.scale_factors = scale_factors
        self.parent_view = parent_view
        self.verbose = verbose
        self.lane_items: List = []
        self.road_marks = RoadMarkLayer(scene, show_road_marks)

        self.update_graphics()

    def _calculate_scale(self) -> float:
        """
        Calculate the appropriate scale factor.

        Returns:
            Scale factor in meters per pixel
        """
        if not self.scale_factors:
            return self.DEFAULT_SCALE

        scale_x, scale_y = self.scale_factors
        return calculate_directional_scale(
            self.connecting_road.inline_path or [], scale_x, scale_y,
            default_scale=self.DEFAULT_SCALE
        )

    def update_graphics(self) -> None:
        """Update all lane graphics based on current connecting road configuration."""
        # Remove existing lanes
        for lane_item in self.lane_items:
            if hasattr(lane_item, 'remove'):
                lane_item.remove()
            elif lane_item.scene() == self.scene:
                self.scene.removeItem(lane_item)
        self.lane_items.clear()

        if not self.connecting_road.inline_path or len(self.connecting_road.inline_path) < 2:
            self.road_marks.update([])
            return

        # Calculate scale
        scale = self._calculate_scale()

        if self.verbose:
            logger.debug("CONNECTING ROAD LANES: %s... Scale: %.6f m/px, "
                         "Lane width: %sm, Lanes: R%d L%d",
                         self.connecting_road.id[:8], scale,
                         self.connecting_road.lane_info.lane_width,
                         self.connecting_road.cr_lane_count_right,
                         self.connecting_road.cr_lane_count_left)

        # Get lane polygons (pass anisotropic scales for correct metric width)
        sx, sy = (self.scale_factors if self.scale_factors
                  else (self.DEFAULT_SCALE, self.DEFAULT_SCALE))
        lane_polygons = self.connecting_road.get_cr_lane_polygons(scale, sx, sy)
        self._update_road_marks(lane_polygons, scale)

        # Create interactive polygon for each lane
        for lane_id, polygon_points in lane_polygons.items():
            if len(polygon_points) >= 3:
                if self.parent_view:
                    # Create interactive polygon with click/hover
                    lane_polygon = InteractiveLanePolygon(
                        lane_id,
                        section_number=1,  # Connecting roads have single section
                        road_id=self.connecting_road.id,
                        polygon_points=polygon_points,
                        parent_view=self.parent_view,
                        is_connecting_road=True  # Flag this as a connecting road lane
                    )
                    self.scene.addItem(lane_polygon)
                    self.lane_items.append(lane_polygon)

                    if self.verbose:
                        logger.debug("  Lane %s: %d points", lane_id, len(polygon_points))
                else:
                    # Fallback: create simple polygon without interactivity
                    polygon = QPolygonF()
                    for x, y in polygon_points:
                        polygon.append(QPointF(x, y))

                    # Choose color based on lane side (darker shades for connecting roads)
                    if lane_id < 0:
                        color = QColor(50, 180, 50, 77)  # Darker green for right lanes
                    else:
                        color = QColor(50, 120, 200, 77)  # Darker blue for left lanes

                    pen = QPen(QColor(200, 200, 200, 150), 1)
                    brush = QBrush(color)

                    polygon_item = self.scene.addPolygon(polygon, pen, brush)
                    polygon_item.setZValue(0.5)
                    self.lane_items.append(polygon_item)

    def remove(self) -> None:
        """Remove all lane graphics from scene."""
        for lane_item in self.lane_items:
            if hasattr(lane_item, 'remove'):
                lane_item.remove()
            elif lane_item.scene() == self.scene:
                self.scene.removeItem(lane_item)
        self.lane_items.clear()
        self.road_marks.clear()

    def set_road_marks_visible(self, visible: bool) -> None:
        """Show or hide the exported road marks along lane edges."""
        self.road_marks.set_visible(visible)

    def _update_road_marks(self, lane_polygons: dict, scale: float) -> None:
        """Cache each lane's outer edge, and the path for the centre lane, for road mark drawing."""
        lanes = {lane.id: lane for section in self.connecting_road.lane_sections for lane in section.lanes}
        path = list(self.connecting_road.inline_path)
        path_s_m = [length * scale for length in cumulative_lengths(path)]
        edges = []
        for lane_id, polygon in lane_polygons.items():
            if lane_id in lanes and len(polygon) >= 3:
                edge = outer_edge_of_lane_polygon(polygon)
                # Lane polygons have one point per path point; otherwise fall back to edge length
                edges.append((lanes[lane_id], edge, scale, path_s_m if len(edge) == len(path) else None))
        if 0 in lanes:
            edges.append((lanes[0], path, scale, path_s_m))
        self.road_marks.update(edges)

    def set_visible(self, visible: bool) -> None:
        """Set visibility of all lane graphics."""
        for lane_item in self.lane_items:
            if hasattr(lane_item, 'setVisible'):
                lane_item.setVisible(visible)

    def update_scale(self, scale_factors: tuple) -> None:
        """
        Update scale factors and regenerate graphics.

        Args:
            scale_factors: Tuple of (scale_x, scale_y) in m/px
        """
        self.scale_factors = scale_factors
        self.update_graphics()
