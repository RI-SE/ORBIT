"""
Lane properties dialog for ORBIT.

Allows editing of individual lane properties.
"""

from typing import TYPE_CHECKING, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from orbit_core.models import Lane, LaneType, LineType, Project, RoadMarkType
from orbit_core.utils import format_enum_name
from orbit_core.utils.lane_fitting import evaluate_fit_quality

from ..utils import ask_yes_no, entity_label, set_combo_by_data, show_warning
from .base_dialog import BaseDialog, InfoIconLabel

if TYPE_CHECKING:
    from orbit_core.models.road import Road


class LanePropertiesDialog(BaseDialog):
    """Dialog for editing lane properties."""

    def __init__(self, lane: Lane, project: Optional[Project] = None, road_id: Optional[str] = None,
                 connecting_road: Optional['Road'] = None, parent=None):
        super().__init__("Lane Properties", parent, min_width=600)

        self.lane = lane
        self.project = project
        self.road_id = road_id
        self.connecting_road = connecting_road  # For connecting road lanes
        if self.connecting_road is None and project is not None and road_id:
            # A connecting road is a road, and the road tree opens it as one.
            # Recognise it here so the same lane gets the same dialog whichever
            # tree it was opened from.
            road = project.get_road(road_id)
            if road is not None and road.is_connecting_road:
                self.connecting_road = road
        # True after accept() if junction connection rows were modified
        self.junction_connections_changed = False
        self.setup_ui()
        self.load_properties()

    def setup_ui(self):
        """Setup the dialog UI."""
        id_layout = self.add_form_group("Lane Identification")
        self.lane_id_label = QLabel()
        self.lane_id_label.setStyleSheet("QLabel { font-weight: bold; }")
        id_layout.addRow("Lane ID:", self.lane_id_label)
        self.position_label = QLabel()
        id_layout.addRow("Position:", self.position_label)

        props_layout = self._create_lane_properties_section()
        self._create_width_controls(props_layout)
        self._create_access_controls(props_layout)

        self.description_label = QLabel()
        self.description_label.setWordWrap(True)
        self.description_label.setStyleSheet("QLabel { color: gray; font-style: italic; }")
        props_layout.addRow("", self.description_label)

        if self.connecting_road is None:
            self._setup_advanced_section()
        if self.project and self.road_id and self.connecting_road is None:
            self._create_boundary_section()
        if self.project and self.road_id and self.connecting_road is None:
            self._create_lane_links_section()
            self._create_junction_connections_section()
        if self.project and self.connecting_road is not None:
            self._create_cr_attachment_section()

        self.create_button_box()
        self.update_description()

    def _create_lane_properties_section(self):
        """Create the lane type and road mark controls."""
        props_layout = self.add_form_group("Lane Properties")

        self.lane_type_combo = QComboBox()
        for lane_type in LaneType:
            self.lane_type_combo.addItem(format_enum_name(lane_type), lane_type)
        self.lane_type_combo.currentIndexChanged.connect(self.on_lane_type_changed)
        props_layout.addRow("Lane Type:", self.lane_type_combo)

        self.road_mark_type_combo = QComboBox()
        for mark_type in RoadMarkType:
            self.road_mark_type_combo.addItem(format_enum_name(mark_type), mark_type)
        props_layout.addRow("Road Mark Type:", self.road_mark_type_combo)

        self.road_mark_color_combo = QComboBox()
        for color in ["white", "yellow", "blue", "green", "red", "orange"]:
            self.road_mark_color_combo.addItem(color.capitalize(), color)
        self.road_mark_color_combo.setToolTip("Color of the road marking (e.g., yellow for center lines)")
        props_layout.addRow("Road Mark Color:", self.road_mark_color_combo)

        self.road_mark_weight_combo = QComboBox()
        for weight in ["standard", "bold"]:
            self.road_mark_weight_combo.addItem(weight.capitalize(), weight)
        self.road_mark_weight_combo.setToolTip("Line weight (bold for edge lines)")
        props_layout.addRow("Road Mark Weight:", self.road_mark_weight_combo)

        self.road_mark_width_spin = QDoubleSpinBox()
        self.road_mark_width_spin.setRange(0.05, 0.50)
        self.road_mark_width_spin.setSingleStep(0.01)
        self.road_mark_width_spin.setDecimals(2)
        self.road_mark_width_spin.setValue(0.12)
        self.road_mark_width_spin.setSuffix(" m")
        self.road_mark_width_spin.setToolTip("Width of the painted road marking in meters")
        props_layout.addRow("Road Mark Width:", self.road_mark_width_spin)
        self._create_dash_controls(props_layout)

        return props_layout

    def _create_dash_controls(self, props_layout):
        """Dash length and gap for broken marks; 0 shows as Default (left to the consumer)."""
        self.dash_length_spin = self._dash_spin("Visible dash length of broken marks")
        props_layout.addRow("Dash Length:", self.dash_length_spin)
        self.dash_gap_spin = self._dash_spin("Gap between dashes of broken marks")
        props_layout.addRow("Dash Gap:", self.dash_gap_spin)

    @staticmethod
    def _dash_spin(tooltip: str) -> QDoubleSpinBox:
        """Spin box in metres where 0 means not set; length and gap are only exported together."""
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 50.0)
        spin.setSingleStep(0.5)
        spin.setDecimals(2)
        spin.setSuffix(" m")
        spin.setSpecialValueText("Default")
        spin.setToolTip(f"{tooltip}. Set both length and gap to export them; Default leaves it to the simulator.")
        return spin

    def _create_width_controls(self, props_layout):
        """Create width controls appropriate for the lane type."""
        self.width_spin = None
        self.width_start_spin = None
        self.width_end_spin = None
        self.width_info_label = None
        self.variable_width_checkbox = None

        is_center_lane = self.lane.id == 0
        is_connecting_road_lane = self.connecting_road is not None

        if is_connecting_road_lane and is_center_lane:
            center_info = QLabel("0.0 m (center lane has no width)")
            center_info.setStyleSheet("QLabel { color: gray; }")
            props_layout.addRow("Width:", center_info)
        elif is_connecting_road_lane:
            self.width_start_spin = QDoubleSpinBox()
            self.width_start_spin.setRange(0.5, 20.0)
            self.width_start_spin.setSingleStep(0.1)
            self.width_start_spin.setDecimals(2)
            self.width_start_spin.setSuffix(" m")
            self.width_start_spin.setToolTip("Lane width at the start of the connecting road (s=0)")
            props_layout.addRow("Width at Start:", self.width_start_spin)

            self.width_end_spin = QDoubleSpinBox()
            self.width_end_spin.setRange(0.5, 20.0)
            self.width_end_spin.setSingleStep(0.1)
            self.width_end_spin.setDecimals(2)
            self.width_end_spin.setSuffix(" m")
            self.width_end_spin.setToolTip("Lane width at the end of the connecting road")
            props_layout.addRow("Width at End:", self.width_end_spin)

            self.width_info_label = QLabel()
            self.width_info_label.setWordWrap(True)
            self.width_info_label.setStyleSheet("QLabel { color: gray; font-style: italic; }")
            props_layout.addRow("", self.width_info_label)

            self.width_start_spin.valueChanged.connect(self.update_width_info)
            self.width_end_spin.valueChanged.connect(self.update_width_info)
        else:
            self.width_spin = QDoubleSpinBox()
            self.width_spin.setRange(0.0, 20.0)
            self.width_spin.setSingleStep(0.1)
            self.width_spin.setValue(3.5)
            self.width_spin.setSuffix(" m")
            self.width_spin.setToolTip("Lane width at start of section (meters)")
            props_layout.addRow("Width at Start:", self.width_spin)

            variable_widget = QWidget()
            variable_layout = QHBoxLayout(variable_widget)
            variable_layout.setContentsMargins(0, 0, 0, 0)

            self.variable_width_checkbox = QCheckBox("Variable width")
            self.variable_width_checkbox.setToolTip("Enable to set different width at end (tapering lane)")
            self.variable_width_checkbox.stateChanged.connect(self._on_variable_width_changed)
            variable_layout.addWidget(self.variable_width_checkbox)

            self.width_end_spin = QDoubleSpinBox()
            self.width_end_spin.setRange(0.0, 20.0)
            self.width_end_spin.setSingleStep(0.1)
            self.width_end_spin.setValue(3.5)
            self.width_end_spin.setSuffix(" m")
            self.width_end_spin.setToolTip("Lane width at end of section (meters)")
            self.width_end_spin.setEnabled(False)
            variable_layout.addWidget(self.width_end_spin)

            props_layout.addRow("Width at End:", variable_widget)

    def _create_access_controls(self, props_layout):
        """Create access restriction checkboxes for path lanes."""
        self.access_widget = QWidget()
        access_layout = QHBoxLayout(self.access_widget)
        access_layout.setContentsMargins(0, 0, 0, 0)

        self.bicycle_access_checkbox = QCheckBox("Bicycle")
        self.bicycle_access_checkbox.setToolTip("Allow bicycle access on this lane")
        access_layout.addWidget(self.bicycle_access_checkbox)

        self.pedestrian_access_checkbox = QCheckBox("Pedestrian")
        self.pedestrian_access_checkbox.setToolTip("Allow pedestrian access on this lane")
        access_layout.addWidget(self.pedestrian_access_checkbox)

        access_layout.addStretch()

        self.access_label_widget = InfoIconLabel(
            "Access",
            "For shared paths, enable both bicycle and pedestrian access.",
            bold=False
        )
        props_layout.addRow(self.access_label_widget, self.access_widget)

    def _create_boundary_section(self):
        """Create the boundary polyline assignment section."""
        boundary_layout = self.add_form_group_with_info(
            "Boundary Polyline",
            "Assign a polyline that defines the outer edge of this lane. "
            "The inner edge is the road centerline (for lane ±1) or adjacent lane boundary."
        )

        self.outer_boundary_combo = QComboBox()
        self.outer_boundary_combo.addItem("(Not assigned)", None)
        self._populate_boundary_polylines(self.outer_boundary_combo)
        boundary_layout.addRow("Outer Boundary:", self.outer_boundary_combo)

        inner_info = QLabel()
        if self.lane.id == -1 or self.lane.id == 1:
            inner_info.setText("Inner boundary: Road centerline")
        else:
            inner_info.setText("Inner boundary: Adjacent lane's outer edge")
        inner_info.setStyleSheet("QLabel { color: gray; font-style: italic; }")
        boundary_layout.addRow("", inner_info)

        fit_widget = QWidget()
        fit_layout = QHBoxLayout(fit_widget)
        fit_layout.setContentsMargins(0, 5, 0, 0)

        self.fit_poly_btn = QPushButton("Fit Polynomial")
        self.fit_poly_btn.setToolTip(
            "Fit width polynomial from outer boundary polyline.\n"
            "This ensures visualization matches OpenDRIVE export."
        )
        self.fit_poly_btn.clicked.connect(self._on_fit_polynomial)
        fit_layout.addWidget(self.fit_poly_btn)

        self.fit_quality_label = QLabel()
        self.fit_quality_label.setStyleSheet("QLabel { color: gray; font-style: italic; }")
        fit_layout.addWidget(self.fit_quality_label)
        fit_layout.addStretch()

        boundary_layout.addRow("", fit_widget)

        self.outer_boundary_combo.currentIndexChanged.connect(self._update_fit_button_state)
        self._update_fit_button_state()

    def _create_lane_links_section(self):
        """Name the lanes this one continues into, at both ends of its section.

        The raw IDs live in the advanced section as bare numbers; here they are
        shown against the road or section they point into, so the link reads the
        same way a junction movement does. A connecting road's lane links are
        derived from its junction movements, so this is for road lanes only.
        """
        road = self.project.get_road(self.road_id)
        if road is None or not road.lane_sections:
            return
        section = self._section_of_lane(road)
        if section is None:
            return

        layout = self.add_form_group_with_info(
            "Lane Links",
            "Which lane this one continues into before and after its section. "
            "Within a road these join its lane sections; at the road's ends "
            "they join the previous or next road."
        )
        for role in ("predecessor", "successor"):
            neighbour, description = self._lane_link_neighbour(road, section, role)
            combo = QComboBox()
            combo.addItem("(none)", None)
            if neighbour is not None:
                for lane in neighbour.get_lanes_sorted():
                    combo.addItem(f"lane {lane.id}", lane.id)
            current = (self.lane.predecessor_id if role == "predecessor"
                       else self.lane.successor_id)
            if current is not None:
                if combo.findData(current) < 0:
                    combo.insertItem(1, f"lane {current} (missing)", current)
                set_combo_by_data(combo, current)
            spin = (self.predecessor_spin if role == "predecessor"
                    else self.successor_spin)
            combo.currentIndexChanged.connect(
                lambda _i, c=combo, sp=spin: sp.setValue(c.currentData() or 0))
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(QLabel(description))
            row_layout.addWidget(combo)
            row_layout.addStretch()
            layout.addRow(f"{role.title()}:", row)

    def _section_of_lane(self, road):
        """The lane section this lane belongs to."""
        for section in road.lane_sections:
            if any(lane is self.lane for lane in section.lanes):
                return section
        return None

    def _lane_link_neighbour(self, road, section, role):
        """The section a link points into, and a label naming where it is."""
        index = road.lane_sections.index(section)
        if role == "predecessor":
            if index > 0:
                previous = road.lane_sections[index - 1]
                return previous, f"section {previous.section_number} of this road"
            other_id, contact = road.predecessor_id, road.predecessor_contact
            junction_id = road.predecessor_junction_id
        else:
            if index < len(road.lane_sections) - 1:
                following = road.lane_sections[index + 1]
                return following, f"section {following.section_number} of this road"
            other_id, contact = road.successor_id, road.successor_contact
            junction_id = road.successor_junction_id

        junction = self._junction_at_road_end(
            road, at_start=(role == "predecessor"), junction_id=junction_id)
        if junction is not None:
            return None, (f"through junction "
                          f"{entity_label(junction.id, junction.name)}"
                          f" — set by its movements below")
        other = self.project.get_road(other_id) if other_id else None
        if other is None or not other.lane_sections:
            return None, "(nothing linked at this end)"
        neighbour = (other.lane_sections[0] if contact == "start"
                     else other.lane_sections[-1])
        return neighbour, entity_label(other.id, other.name, kind="road")

    def _junction_at_road_end(self, road, at_start: bool, junction_id=None):
        """The junction this road end meets, whether or not it is linked by ID.

        Roads often carry no explicit junction ID; membership is recorded on
        the junction instead, so fall back to that rather than reporting the
        end as unconnected.
        """
        if junction_id:
            return self.project.get_junction(junction_id)
        for junction in self.project.junctions:
            if road.id not in junction.connected_road_ids:
                continue
            if self.project._junction_touches_road_start(junction, road) == at_start:
                return junction
        return None

    def _create_junction_connections_section(self):
        """List this lane's junction movements, editable beyond this lane's own end."""
        self._connection_rows = []
        connections = self._find_lane_connections()
        if not connections:
            return
        layout = self._movements_group(
            "Movements through junctions that start or end in this lane, shown "
            "whole. Choose which connecting road and connecting-road lane "
            "carries each one. To add or remove movements, use Edit Junction "
            "Lane Connections on the road."
        )
        for junction, lane_connection in connections:
            self._add_connection_row(layout, junction, lane_connection)

    def _movements_group(self, info_text: str):
        """Group box used for junction movements on any kind of lane."""
        return self.add_form_group_with_info("Junction Movements", info_text)

    def _movement_row_label(self, junction, lane_connection) -> str:
        """Left-hand label naming the movement and its junction."""
        return (f"{lane_connection.get_turn_type_display()} "
                f"(junction {entity_label(junction.id, junction.name)}):")

    def _road_lane_text(self, road_id, lane_id, this_end: bool) -> str:
        """A road-and-lane end of a movement, as plain text."""
        road = self.project.get_road(road_id)
        label = entity_label(road_id, road.name if road else None, kind="road")
        suffix = " (this lane)" if this_end else ""
        return f"{label} lane {lane_id}{suffix}"

    def _find_lane_connections(self):
        """Junction lane connections where this lane is the source or target."""
        result = []
        for junction in self.project.junctions:
            for lc in junction.lane_connections:
                if ((lc.from_road_id == self.road_id and lc.from_lane_id == self.lane.id)
                        or (lc.to_road_id == self.road_id and lc.to_lane_id == self.lane.id)):
                    result.append((junction, lc))
        return result

    def _add_connection_row(self, layout, junction, lane_connection):
        """Add one editable row: connecting road combo + connecting lane combo."""
        outgoing = (lane_connection.from_road_id == self.road_id
                    and lane_connection.from_lane_id == self.lane.id)
        label = self._movement_row_label(junction, lane_connection)

        cr_combo = QComboBox()
        for cr_id in junction.connecting_road_ids:
            cr = self.project.get_road(cr_id)
            cr_combo.addItem(
                entity_label(cr_id, cr.name if cr else None, kind="connecting road"),
                cr_id)
        set_combo_by_data(cr_combo, lane_connection.connecting_road_id)

        lane_combo = QComboBox()
        self._populate_connecting_lanes(lane_combo, cr_combo.currentData(),
                                        lane_connection.connecting_lane_id)
        cr_combo.currentIndexChanged.connect(
            lambda _idx, cc=cr_combo, lc_combo=lane_combo:
            self._populate_connecting_lanes(lc_combo, cc.currentData(), None))

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(QLabel("from"))
        row_layout.addWidget(QLabel(self._road_lane_text(
            lane_connection.from_road_id, lane_connection.from_lane_id,
            this_end=outgoing)))
        row_layout.addWidget(QLabel("→"))
        row_layout.addWidget(cr_combo, 2)
        row_layout.addWidget(QLabel("lane"))
        row_layout.addWidget(lane_combo, 1)
        row_layout.addWidget(QLabel("→ to"))
        row_layout.addWidget(QLabel(self._road_lane_text(
            lane_connection.to_road_id, lane_connection.to_lane_id,
            this_end=not outgoing)))
        row_layout.addStretch()
        layout.addRow(label, row)
        self._connection_rows.append((lane_connection, cr_combo, lane_combo))

    def _populate_connecting_lanes(self, combo: QComboBox, cr_id, current_lane_id):
        """Fill combo with the connecting road's driving lane IDs."""
        combo.clear()
        cr = self.project.get_road(cr_id) if cr_id else None
        lane_ids = []
        if cr and cr.lane_sections:
            lane_ids = [lane.id for lane in cr.lane_sections[0].lanes if lane.id != 0]
        elif cr:
            lane_ids = ([i for i in range(1, cr.cr_lane_count_left + 1)]
                        + [-i for i in range(1, cr.cr_lane_count_right + 1)])
        for lane_id in sorted(lane_ids, reverse=True):
            combo.addItem(str(lane_id), lane_id)
        if current_lane_id is not None:
            set_combo_by_data(combo, current_lane_id)

    def _create_cr_attachment_section(self):
        """Editable incoming/outgoing road-lane attachments for a connecting road lane."""
        self._attachment_rows = []
        junction = self.project.get_junction(self.connecting_road.junction_id)
        if junction is None:
            return
        connections = [
            lc for lc in junction.lane_connections
            if lc.connecting_road_id == self.connecting_road.id
            and lc.connecting_lane_id == self.lane.id
        ]
        if not connections:
            return
        layout = self._movements_group(
            "Movements carried by this connecting-road lane, shown whole. Pick "
            "a different road lane at either end to reattach one."
        )
        for lane_connection in connections:
            self._add_attachment_row(layout, junction, lane_connection)

    def _add_attachment_row(self, layout, junction, lane_connection):
        """Add one row: from-road lane combo → to-road lane combo."""
        from_road = self.project.get_road(lane_connection.from_road_id)
        to_road = self.project.get_road(lane_connection.to_road_id)
        from_combo = self._road_end_lane_combo(
            junction, from_road, lane_connection.from_lane_id)
        to_combo = self._road_end_lane_combo(
            junction, to_road, lane_connection.to_lane_id)

        from_label = entity_label(
            lane_connection.from_road_id,
            from_road.name if from_road else None, kind="road")
        to_label = entity_label(
            lane_connection.to_road_id,
            to_road.name if to_road else None, kind="road")
        this_cr = entity_label(
            self.connecting_road.id, self.connecting_road.name,
            kind="connecting road")

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(QLabel(f"from {from_label} lane"))
        row_layout.addWidget(from_combo)
        row_layout.addWidget(QLabel(
            f"→ {this_cr} lane {self.lane.id} (this lane) → to {to_label} lane"))
        row_layout.addWidget(to_combo)
        row_layout.addStretch()
        layout.addRow(self._movement_row_label(junction, lane_connection), row)
        self._attachment_rows.append((lane_connection, from_combo, to_combo))

    def _road_end_lane_combo(self, junction, road, current_lane_id) -> QComboBox:
        """Combo with the road's lane IDs at its junction-adjacent section."""
        combo = QComboBox()
        lane_ids = []
        if road is not None and road.lane_sections:
            touches_start = self.project._junction_touches_road_start(junction, road)
            section = (road.lane_sections[0] if touches_start
                       else road.lane_sections[-1])
            lane_ids = [lane.id for lane in section.lanes if lane.id != 0]
        for lane_id in sorted(lane_ids, reverse=True):
            combo.addItem(str(lane_id), lane_id)
        if current_lane_id is not None:
            set_combo_by_data(combo, current_lane_id)
            if combo.currentData() != current_lane_id:
                # Keep a stale reference visible instead of silently changing it
                combo.insertItem(0, str(current_lane_id), current_lane_id)
                combo.setCurrentIndex(0)
        return combo

    def _populate_boundary_polylines(self, combo: QComboBox):
        """Populate combo box with boundary polylines from the road."""
        if not self.project or not self.road_id:
            return

        road = self.project.get_road(self.road_id)
        if not road:
            return

        # Add lane boundary polylines assigned to this road
        for polyline_id in road.polyline_ids:
            polyline = self.project.get_polyline(polyline_id)
            if polyline and polyline.line_type == LineType.LANE_BOUNDARY:
                # Find polyline number in project (1-based index)
                polyline_number = None
                for i, p in enumerate(self.project.polylines):
                    if p.id == polyline.id:
                        polyline_number = i + 1
                        break

                if polyline_number is not None:
                    display_text = f"Polyline {polyline_number} ({polyline.point_count()} pts)"
                else:
                    display_text = f"Polyline ({polyline.point_count()} pts)"
                combo.addItem(display_text, polyline_id)

    def _setup_advanced_section(self):
        """Setup the collapsible Advanced section with two-column layout."""
        # Create collapsible toggle
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setStyleSheet("QToolButton { border: none; }")
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.setText("Advanced")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setChecked(False)
        self.advanced_toggle.clicked.connect(self._toggle_advanced)

        self.get_main_layout().addWidget(self.advanced_toggle)

        # Scroll area for the advanced content
        self.advanced_scroll = QScrollArea()
        self.advanced_scroll.setWidgetResizable(True)
        self.advanced_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.advanced_scroll.setMaximumHeight(400)

        self.advanced_widget = QWidget()
        advanced_layout = QVBoxLayout(self.advanced_widget)
        advanced_layout.setContentsMargins(10, 5, 10, 10)

        # === TWO-COLUMN ROW ===
        columns_widget = QWidget()
        columns_layout = QHBoxLayout(columns_widget)
        columns_layout.setContentsMargins(0, 0, 0, 0)
        columns_layout.setSpacing(10)

        # LEFT COLUMN: Width Polynomial + Speed Limit
        left_group = QGroupBox("Width && Speed")
        left_layout = QFormLayout(left_group)
        left_layout.setVerticalSpacing(4)

        # Width b coefficient (linear)
        self.width_b_spin = QDoubleSpinBox()
        self.width_b_spin.setRange(-1.0, 1.0)
        self.width_b_spin.setSingleStep(0.001)
        self.width_b_spin.setDecimals(4)
        self.width_b_spin.setValue(0.0)
        self.width_b_spin.setToolTip("Linear coefficient: width change per meter (m/m)")
        left_layout.addRow("b (linear):", self.width_b_spin)

        # Width c coefficient (quadratic)
        self.width_c_spin = QDoubleSpinBox()
        self.width_c_spin.setRange(-0.1, 0.1)
        self.width_c_spin.setSingleStep(0.0001)
        self.width_c_spin.setDecimals(5)
        self.width_c_spin.setValue(0.0)
        self.width_c_spin.setToolTip("Quadratic coefficient (m/m²)")
        left_layout.addRow("c (quad):", self.width_c_spin)

        # Width d coefficient (cubic)
        self.width_d_spin = QDoubleSpinBox()
        self.width_d_spin.setRange(-0.01, 0.01)
        self.width_d_spin.setSingleStep(0.00001)
        self.width_d_spin.setDecimals(6)
        self.width_d_spin.setValue(0.0)
        self.width_d_spin.setToolTip("Cubic coefficient (m/m³)")
        left_layout.addRow("d (cubic):", self.width_d_spin)

        # Speed limit value
        speed_widget = QWidget()
        speed_layout = QHBoxLayout(speed_widget)
        speed_layout.setContentsMargins(0, 0, 0, 0)

        self.speed_limit_spin = QSpinBox()
        self.speed_limit_spin.setRange(0, 300)
        self.speed_limit_spin.setValue(0)
        self.speed_limit_spin.setSpecialValueText("Inherit")
        self.speed_limit_spin.setToolTip("0 = inherit road speed limit")
        speed_layout.addWidget(self.speed_limit_spin)

        self.speed_unit_combo = QComboBox()
        self.speed_unit_combo.addItem("km/h", "km/h")
        self.speed_unit_combo.addItem("mph", "mph")
        self.speed_unit_combo.addItem("m/s", "m/s")
        speed_layout.addWidget(self.speed_unit_combo)

        left_layout.addRow("Speed:", speed_widget)

        columns_layout.addWidget(left_group)

        # RIGHT COLUMN: OpenDRIVE 1.8 Attributes + Lane Links
        right_group = QGroupBox("OpenDRIVE 1.8")
        right_layout = QFormLayout(right_group)
        right_layout.setVerticalSpacing(4)

        # Direction attribute
        self.direction_combo = QComboBox()
        self.direction_combo.addItem("(Not set)", None)
        self.direction_combo.addItem("Standard", "standard")
        self.direction_combo.addItem("Reversed", "reversed")
        self.direction_combo.addItem("Both", "both")
        self.direction_combo.setToolTip("Direction of travel in the lane (V1.8)")
        right_layout.addRow("Direction:", self.direction_combo)

        # Advisory attribute
        self.advisory_combo = QComboBox()
        self.advisory_combo.addItem("(Not set)", None)
        self.advisory_combo.addItem("None", "none")
        self.advisory_combo.addItem("Inner", "inner")
        self.advisory_combo.addItem("Outer", "outer")
        self.advisory_combo.addItem("Both", "both")
        self.advisory_combo.setToolTip("Advisory restriction for shared lanes (V1.8)")
        right_layout.addRow("Advisory:", self.advisory_combo)

        # Level checkbox
        self.level_checkbox = QCheckBox("Level")
        self.level_checkbox.setToolTip("If checked, lane stays level and doesn't follow road superelevation")
        right_layout.addRow("", self.level_checkbox)

        # Predecessor link
        self.predecessor_spin = QSpinBox()
        self.predecessor_spin.setRange(-99, 99)
        self.predecessor_spin.setValue(0)
        self.predecessor_spin.setSpecialValueText("(None)")
        self.predecessor_spin.setToolTip("Lane ID of predecessor lane (0 = none)")
        right_layout.addRow("Predecessor:", self.predecessor_spin)

        # Successor link
        self.successor_spin = QSpinBox()
        self.successor_spin.setRange(-99, 99)
        self.successor_spin.setValue(0)
        self.successor_spin.setSpecialValueText("(None)")
        self.successor_spin.setToolTip("Lane ID of successor lane (0 = none)")
        right_layout.addRow("Successor:", self.successor_spin)

        columns_layout.addWidget(right_group)

        advanced_layout.addWidget(columns_widget)

        # === FULL-WIDTH TABLES ===
        # Materials section
        self._setup_materials_section(advanced_layout)

        # Heights section
        self._setup_heights_section(advanced_layout)

        # Put advanced_widget in scroll area
        self.advanced_scroll.setWidget(self.advanced_widget)
        self.advanced_scroll.setVisible(False)
        self.get_main_layout().addWidget(self.advanced_scroll)

    def _toggle_advanced(self, checked: bool):
        """Toggle visibility of advanced section."""
        self.advanced_scroll.setVisible(checked)
        if checked:
            self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow)
        else:
            self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)

    def _setup_materials_section(self, parent_layout: QVBoxLayout):
        """Setup the materials table section."""
        materials_group = QGroupBox()
        materials_layout = QVBoxLayout(materials_group)

        materials_title = InfoIconLabel(
            "Materials",
            "Surface properties along the lane (friction, roughness)"
        )
        materials_layout.addWidget(materials_title)

        # Materials table
        self.materials_table = QTableWidget(0, 4)
        self.materials_table.setHorizontalHeaderLabels(["S-Offset", "Friction", "Roughness", "Surface"])
        self.materials_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.materials_table.setMinimumHeight(80)
        materials_layout.addWidget(self.materials_table)

        # Add/Remove buttons
        materials_btn_widget = QWidget()
        materials_btn_layout = QHBoxLayout(materials_btn_widget)
        materials_btn_layout.setContentsMargins(0, 0, 0, 0)
        materials_btn_layout.addStretch()

        self.add_material_btn = QPushButton("+ Add")
        self.add_material_btn.clicked.connect(self._add_material_row)
        materials_btn_layout.addWidget(self.add_material_btn)

        self.remove_material_btn = QPushButton("- Remove")
        self.remove_material_btn.clicked.connect(self._remove_material_row)
        materials_btn_layout.addWidget(self.remove_material_btn)

        materials_layout.addWidget(materials_btn_widget)
        parent_layout.addWidget(materials_group)

    def _setup_heights_section(self, parent_layout: QVBoxLayout):
        """Setup the heights table section."""
        heights_group = QGroupBox()
        heights_layout = QVBoxLayout(heights_group)

        heights_title = InfoIconLabel(
            "Heights",
            "Lane height offsets (for sidewalks, curbs)"
        )
        heights_layout.addWidget(heights_title)

        # Heights table
        self.heights_table = QTableWidget(0, 3)
        self.heights_table.setHorizontalHeaderLabels(["S-Offset", "Inner", "Outer"])
        self.heights_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.heights_table.setMinimumHeight(80)
        heights_layout.addWidget(self.heights_table)

        # Add/Remove buttons
        heights_btn_widget = QWidget()
        heights_btn_layout = QHBoxLayout(heights_btn_widget)
        heights_btn_layout.setContentsMargins(0, 0, 0, 0)
        heights_btn_layout.addStretch()

        self.add_height_btn = QPushButton("+ Add")
        self.add_height_btn.clicked.connect(self._add_height_row)
        heights_btn_layout.addWidget(self.add_height_btn)

        self.remove_height_btn = QPushButton("- Remove")
        self.remove_height_btn.clicked.connect(self._remove_height_row)
        heights_btn_layout.addWidget(self.remove_height_btn)

        heights_layout.addWidget(heights_btn_widget)
        parent_layout.addWidget(heights_group)

    def _add_material_row(self):
        """Add a new material row to the table."""
        row = self.materials_table.rowCount()
        self.materials_table.insertRow(row)

        # Default values
        self.materials_table.setItem(row, 0, QTableWidgetItem("0.0"))  # s_offset
        self.materials_table.setItem(row, 1, QTableWidgetItem("0.8"))  # friction
        self.materials_table.setItem(row, 2, QTableWidgetItem("0.01"))  # roughness
        self.materials_table.setItem(row, 3, QTableWidgetItem("asphalt"))  # surface

    def _remove_material_row(self):
        """Remove the selected material row."""
        current_row = self.materials_table.currentRow()
        if current_row >= 0:
            self.materials_table.removeRow(current_row)

    def _add_height_row(self):
        """Add a new height row to the table."""
        row = self.heights_table.rowCount()
        self.heights_table.insertRow(row)

        # Default values
        self.heights_table.setItem(row, 0, QTableWidgetItem("0.0"))  # s_offset
        self.heights_table.setItem(row, 1, QTableWidgetItem("0.0"))  # inner
        self.heights_table.setItem(row, 2, QTableWidgetItem("0.0"))  # outer

    def _remove_height_row(self):
        """Remove the selected height row."""
        current_row = self.heights_table.currentRow()
        if current_row >= 0:
            self.heights_table.removeRow(current_row)

    def _load_materials_table(self):
        """Load materials from lane into the table."""
        self.materials_table.setRowCount(0)
        for material in self.lane.materials:
            row = self.materials_table.rowCount()
            self.materials_table.insertRow(row)
            # Unpack tuple: (s_offset, friction, roughness, surface)
            if len(material) >= 4:
                s_offset, friction, roughness, surface = material[:4]
            else:
                s_offset = material[0]
                friction = material[1] if len(material) > 1 else 0.8
                roughness = material[2] if len(material) > 2 else 0.01
                surface = "asphalt"
            self.materials_table.setItem(row, 0, QTableWidgetItem(str(s_offset)))
            self.materials_table.setItem(row, 1, QTableWidgetItem(str(friction)))
            self.materials_table.setItem(row, 2, QTableWidgetItem(str(roughness)))
            self.materials_table.setItem(row, 3, QTableWidgetItem(str(surface)))

    def _load_heights_table(self):
        """Load heights from lane into the table."""
        self.heights_table.setRowCount(0)
        for height in self.lane.heights:
            row = self.heights_table.rowCount()
            self.heights_table.insertRow(row)
            # Unpack tuple: (s_offset, inner, outer)
            if len(height) >= 3:
                s_offset, inner, outer = height[:3]
            else:
                s_offset = height[0]
                inner = height[1] if len(height) > 1 else 0.0
                outer = 0.0
            self.heights_table.setItem(row, 0, QTableWidgetItem(str(s_offset)))
            self.heights_table.setItem(row, 1, QTableWidgetItem(str(inner)))
            self.heights_table.setItem(row, 2, QTableWidgetItem(str(outer)))

    def _get_materials_from_table(self) -> list:
        """Get materials list from table."""
        materials = []
        for row in range(self.materials_table.rowCount()):
            try:
                item0 = self.materials_table.item(row, 0)
                item1 = self.materials_table.item(row, 1)
                item2 = self.materials_table.item(row, 2)
                item3 = self.materials_table.item(row, 3)
                s_offset = float(item0.text()) if item0 else 0.0
                friction = float(item1.text()) if item1 else 0.8
                roughness = float(item2.text()) if item2 else 0.01
                surface = item3.text() if item3 else "asphalt"
                materials.append((s_offset, friction, roughness, surface))
            except ValueError:
                continue
        return materials

    def _get_heights_from_table(self) -> list:
        """Get heights list from table."""
        heights = []
        for row in range(self.heights_table.rowCount()):
            try:
                s_offset = float(self.heights_table.item(row, 0).text()) if self.heights_table.item(row, 0) else 0.0
                inner = float(self.heights_table.item(row, 1).text()) if self.heights_table.item(row, 1) else 0.0
                outer = float(self.heights_table.item(row, 2).text()) if self.heights_table.item(row, 2) else 0.0
                heights.append((s_offset, inner, outer))
            except ValueError:
                continue
        return heights

    def load_properties(self):
        """Load lane properties into the form."""
        # Set lane ID display
        self.lane_id_label.setText(self.lane.get_display_name())
        self.position_label.setText(self.lane.get_display_position())

        # Set lane type
        set_combo_by_data(self.lane_type_combo, self.lane.lane_type)

        # Set road mark type
        set_combo_by_data(self.road_mark_type_combo, self.lane.road_mark_type)

        # Set road mark styling
        set_combo_by_data(self.road_mark_color_combo, self.lane.road_mark_color)
        set_combo_by_data(self.road_mark_weight_combo, self.lane.road_mark_weight)
        self.road_mark_width_spin.setValue(self.lane.road_mark_width)
        self.dash_length_spin.setValue(self.lane.road_mark_line_length or 0.0)
        self.dash_gap_spin.setValue(self.lane.road_mark_line_space or 0.0)

        # Set width based on lane type
        if self.width_spin is not None:
            # Regular road lane - load start width
            self.width_spin.setValue(self.lane.width)
            # Load end width and variable width state
            if self.variable_width_checkbox is not None and self.width_end_spin is not None:
                # has_variable_width can be True from polynomial coefficients even if width_end is None
                if self.lane.width_end is not None and self.lane.width_end != self.lane.width:
                    self.variable_width_checkbox.setChecked(True)
                    self.width_end_spin.setValue(self.lane.width_end)
                    self.width_end_spin.setEnabled(True)
                else:
                    self.variable_width_checkbox.setChecked(False)
                    self.width_end_spin.setValue(self.lane.width)
                    self.width_end_spin.setEnabled(False)
        elif self.width_start_spin is not None and self.width_end_spin is not None:
            # Connecting road driving lane - load from lane object
            self.width_start_spin.setValue(self.lane.width)
            self.width_end_spin.setValue(self.lane.get_width_at_end())

            self.update_width_info()

        # Set access restrictions
        self.bicycle_access_checkbox.setChecked('bicycle' in self.lane.access_restrictions)
        self.pedestrian_access_checkbox.setChecked('pedestrian' in self.lane.access_restrictions)

        # Update access visibility based on lane type
        self.update_access_visibility()

        # Load advanced section values (if available - not for connecting road lanes)
        if hasattr(self, 'width_b_spin'):
            self.width_b_spin.setValue(self.lane.width_b)
            self.width_c_spin.setValue(self.lane.width_c)
            self.width_d_spin.setValue(self.lane.width_d)

            # Speed limit - convert from m/s if stored
            if self.lane.speed_limit is not None:
                # Convert to display unit
                speed_val = self.lane.speed_limit
                unit = self.lane.speed_limit_unit
                if unit == "m/s":
                    # Show as m/s
                    self.speed_limit_spin.setValue(int(speed_val))
                    set_combo_by_data(self.speed_unit_combo, "m/s")
                elif unit == "km/h":
                    self.speed_limit_spin.setValue(int(speed_val))
                    set_combo_by_data(self.speed_unit_combo, "km/h")
                elif unit == "mph":
                    self.speed_limit_spin.setValue(int(speed_val))
                    set_combo_by_data(self.speed_unit_combo, "mph")
                else:
                    # Default assume m/s, convert to km/h for display
                    self.speed_limit_spin.setValue(int(speed_val * 3.6))
                    set_combo_by_data(self.speed_unit_combo, "km/h")
            else:
                self.speed_limit_spin.setValue(0)

            # Load V1.8 attributes
            set_combo_by_data(self.direction_combo, self.lane.direction)
            set_combo_by_data(self.advisory_combo, self.lane.advisory)
            self.level_checkbox.setChecked(self.lane.level)

            # Load lane links
            if self.lane.predecessor_id is not None:
                self.predecessor_spin.setValue(self.lane.predecessor_id)
            else:
                self.predecessor_spin.setValue(0)

            if self.lane.successor_id is not None:
                self.successor_spin.setValue(self.lane.successor_id)
            else:
                self.successor_spin.setValue(0)

            # Load materials and heights tables
            self._load_materials_table()
            self._load_heights_table()

            # Expand advanced section if any values are non-default
            has_non_default = (
                self.lane.width_b != 0.0 or
                self.lane.width_c != 0.0 or
                self.lane.width_d != 0.0 or
                self.lane.speed_limit is not None or
                self.lane.direction is not None or
                self.lane.advisory is not None or
                self.lane.level or
                self.lane.predecessor_id is not None or
                self.lane.successor_id is not None or
                len(self.lane.materials) > 0 or
                len(self.lane.heights) > 0
            )
            if has_non_default:
                self.advanced_toggle.setChecked(True)
                self._toggle_advanced(True)

        # Set boundary selection (if available)
        if self.project and self.road_id:
            # Outer boundary - use right_boundary_id for right lanes, left_boundary_id for left lanes
            outer_boundary_id = (self.lane.right_boundary_id if self.lane.id < 0
                                 else self.lane.left_boundary_id)
            if outer_boundary_id:
                set_combo_by_data(self.outer_boundary_combo, outer_boundary_id)

    def _on_variable_width_changed(self, state: int):
        """Handle variable width checkbox state change."""
        enabled = state == Qt.CheckState.Checked.value
        if hasattr(self, 'width_end_spin') and self.width_end_spin is not None:
            self.width_end_spin.setEnabled(enabled)
            if not enabled:
                # When disabling, sync end width to start width
                if hasattr(self, 'width_spin') and self.width_spin is not None:
                    self.width_end_spin.setValue(self.width_spin.value())

    def on_lane_type_changed(self):
        """Handle lane type change."""
        self.update_description()
        self.update_access_visibility()

    def update_width_info(self):
        """Update the width transition info label for connecting road lanes."""
        if self.width_info_label is None or self.width_start_spin is None or self.width_end_spin is None:
            return

        start_width = self.width_start_spin.value()
        end_width = self.width_end_spin.value()
        diff = end_width - start_width

        if abs(diff) < 0.01:
            self.width_info_label.setText("<i>Constant width along the connecting road.</i>")
        elif diff > 0:
            self.width_info_label.setText(
                f"<i>Lane width increases by {diff:.2f}m (linear transition).</i>"
            )
        else:
            self.width_info_label.setText(
                f"<i>Lane width decreases by {abs(diff):.2f}m (linear transition).</i>"
            )

    def update_access_visibility(self):
        """Show/hide access restrictions based on lane type."""
        lane_type = self.lane_type_combo.currentData()
        # Show access restrictions for path-related lane types
        is_path_lane = lane_type in (LaneType.BIKING, LaneType.SIDEWALK, LaneType.WALKING)
        self.access_widget.setVisible(is_path_lane)
        self.access_label_widget.setVisible(is_path_lane)

    def _update_fit_button_state(self):
        """Update Fit Polynomial button enabled state based on boundary selection."""
        if not hasattr(self, 'fit_poly_btn'):
            return

        outer_id = self.outer_boundary_combo.currentData()

        # Enable button when outer boundary is assigned
        self.fit_poly_btn.setEnabled(outer_id is not None)

    def _on_fit_polynomial(self):
        """Fit polynomial from outer boundary polyline."""
        if not self.project or not self.road_id:
            return

        # Get the road and centerline
        road = self.project.get_road(self.road_id)
        if not road:
            show_warning(self, "Road not found.", "Error")
            return

        centerline = self.project.get_polyline(road.centerline_id)
        if not centerline or len(centerline.points) < 2:
            show_warning(self, "Road has no valid centerline.", "Error")
            return

        # Get outer boundary polyline
        outer_id = self.outer_boundary_combo.currentData()
        if not outer_id:
            show_warning(self, "Outer boundary must be assigned.", "Error")
            return

        outer_poly = self.project.get_polyline(outer_id)
        if not outer_poly:
            show_warning(self, "Could not find boundary polyline.", "Error")
            return

        if len(outer_poly.points) < 2:
            show_warning(self, "Boundary polyline must have at least 2 points.", "Error")
            return

        # Get scale factor for conversion to meters (m/pixel)
        scale = 1.0  # Default: assume 1 pixel = 1 meter
        has_georef = False
        # Find MainWindow via QApplication
        from PyQt6.QtWidgets import QApplication
        for widget in QApplication.topLevelWidgets():
            if hasattr(widget, '_cached_transformer') and widget._cached_transformer:
                scale_x, scale_y = widget._cached_transformer.get_scale_factor()
                scale = (scale_x + scale_y) / 2  # Average of x and y scales
                has_georef = True
                break

        if not has_georef:
            if not ask_yes_no(
                self,
                "No georeferencing (control points) found.\n\n"
                "The fitting will use pixel coordinates directly, which may produce "
                "incorrect results. Add control points for accurate metric conversion.\n\n"
                "Continue anyway?",
                "No Georeferencing"
            ):
                return

        # Import fitting function
        from orbit_core.utils.lane_fitting import fit_single_lane_width

        # Fit the polynomial (measures distance from centerline to outer boundary)
        try:
            a, b, c, d, rmse = fit_single_lane_width(
                centerline_points=centerline.points,
                boundary_points=outer_poly.points,
                lane_id=self.lane.id,
                scale=scale
            )
        except ValueError as e:
            show_warning(self, str(e), "Fitting Error")
            return

        # Evaluate quality
        quality_level, quality_msg = evaluate_fit_quality(rmse)

        # Show confirmation dialog with quality info and delete option
        color = {
            "excellent": "green",
            "good": "blue",
            "acceptable": "orange",
            "poor": "red"
        }.get(quality_level, "black")

        scale_info = f"Scale: {scale:.6f} m/px" if scale != 1.0 else "Scale: 1.0 (no georeferencing)"

        # Create custom dialog with checkbox
        from PyQt6.QtWidgets import QDialogButtonBox
        confirm_dialog = QDialog(self)
        confirm_dialog.setWindowTitle("Fit Polynomial")
        dialog_layout = QVBoxLayout(confirm_dialog)

        # Info label
        info_label = QLabel(
            f"<b>Polynomial fitting complete!</b><br><br>"
            f"<span style='color:{color}'>{quality_msg}</span><br><br>"
            f"<b>Coefficients:</b><br>"
            f"• a (width at start): {a:.4f} m<br>"
            f"• b (linear): {b:.6f} m/m<br>"
            f"• c (quadratic): {c:.8f} m/m²<br>"
            f"• d (cubic): {d:.10f} m/m³<br><br>"
            f"<small>{scale_info}</small>"
        )
        dialog_layout.addWidget(info_label)

        # Delete polyline checkbox
        delete_checkbox = QCheckBox("Delete boundary polyline after fitting")
        delete_checkbox.setChecked(True)  # Default to delete
        delete_checkbox.setToolTip("Remove the boundary polyline from the project (recommended to reduce clutter)")
        dialog_layout.addWidget(delete_checkbox)

        # Buttons
        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(confirm_dialog.accept)
        button_box.rejected.connect(confirm_dialog.reject)
        dialog_layout.addWidget(button_box)

        if confirm_dialog.exec() == QDialog.DialogCode.Accepted:
            delete_polyline = delete_checkbox.isChecked()
            # Update width fields in UI
            if self.width_spin is not None:
                self.width_spin.setValue(a)
            if self.variable_width_checkbox is not None:
                self.variable_width_checkbox.setChecked(False)
            if self.width_end_spin is not None:
                self.width_end_spin.setValue(a)
                self.width_end_spin.setEnabled(False)

            # Update polynomial coefficients in UI (if advanced section exists)
            if hasattr(self, 'width_b_spin'):
                self.width_b_spin.setValue(b)
                self.width_c_spin.setValue(c)
                self.width_d_spin.setValue(d)

                # Expand advanced section to show the result
                if hasattr(self, 'advanced_toggle'):
                    self.advanced_toggle.setChecked(True)
                    self._toggle_advanced(True)

            # Clear boundary selection
            self.outer_boundary_combo.setCurrentIndex(0)

            # Delete the boundary polyline if requested
            if delete_polyline and outer_id:
                # Remove from road's polyline list
                if road and outer_id in road.polyline_ids:
                    road.polyline_ids.remove(outer_id)
                # Remove from project
                self.project.remove_polyline(outer_id)
                # Remove graphics from ImageView
                for widget in QApplication.topLevelWidgets():
                    if hasattr(widget, 'image_view'):
                        image_view = widget.image_view
                        if outer_id in image_view.polyline_items:
                            image_view.polyline_items[outer_id].remove()
                            del image_view.polyline_items[outer_id]
                        # Remove s-offset labels if they exist
                        if outer_id in image_view.soffset_labels:
                            for text_item, bg_item in image_view.soffset_labels[outer_id]:
                                if text_item.scene() == image_view.scene:
                                    image_view.scene.removeItem(text_item)
                                if bg_item.scene() == image_view.scene:
                                    image_view.scene.removeItem(bg_item)
                            del image_view.soffset_labels[outer_id]
                        break

            # Update quality label
            self.fit_quality_label.setText(quality_msg)
            self.fit_quality_label.setStyleSheet(f"QLabel {{ color: {color}; font-style: italic; }}")

    def update_description(self):
        """Update the description based on lane type."""
        lane_type = self.lane_type_combo.currentData()

        descriptions = {
            LaneType.NONE: "Space on the outermost edge of the road. Used for center reference lane.",
            LaneType.DRIVING: "Normal drivable road that is not one of the other types.",
            LaneType.STOP: "Hard shoulder on motorways for emergency stops.",
            LaneType.SHOULDER: "Soft border at the edge of the road.",
            LaneType.BIKING: "Lane that is reserved for cyclists.",
            LaneType.SIDEWALK: "Pedestrian pathway (deprecated; use walking instead).",
            LaneType.BORDER: "Hard border at the edge of the road. Same height as drivable lane.",
            LaneType.RESTRICTED: "Lane on which cars should not drive. Same height as drivable lanes.",
            LaneType.PARKING: "Lane with parking spaces.",
            LaneType.BIDIRECTIONAL: "Two-way traffic lane for narrow roads.",
            LaneType.MEDIAN: "Lane between driving lanes that lead in opposite directions.",
            LaneType.CURB: "Curb at the edge of the road. Different height than adjacent lanes.",
            LaneType.ENTRY: "Acceleration lane parallel to main road merging into it.",
            LaneType.EXIT: "Deceleration lane parallel to main road leading away from it.",
            LaneType.ON_RAMP: "Ramp leading to a motorway from rural or urban roads.",
            LaneType.OFF_RAMP: "Ramp leading away from a motorway onto rural or urban roads.",
            LaneType.CONNECTING_RAMP: "Ramp that connects two motorways.",
            LaneType.SLIP_LANE: "Change roads without driving into main intersection.",
            LaneType.WALKING: "Lane on which pedestrians can walk.",
            LaneType.ROAD_WORKS: "Work zone lane.",
        }

        description = descriptions.get(lane_type, "")
        self.description_label.setText(description)

    def accept(self):
        """Save changes and accept dialog."""
        # Update lane properties
        self.lane.lane_type = self.lane_type_combo.currentData()
        self.lane.road_mark_type = self.road_mark_type_combo.currentData()

        # Update road mark styling
        self.lane.road_mark_color = self.road_mark_color_combo.currentData()
        self.lane.road_mark_weight = self.road_mark_weight_combo.currentData()
        self.lane.road_mark_width = self.road_mark_width_spin.value()
        length, gap = self.dash_length_spin.value(), self.dash_gap_spin.value()
        both_set = length > 0 and gap > 0
        self.lane.road_mark_line_length = length if both_set else None
        self.lane.road_mark_line_space = gap if both_set else None

        # Update width based on lane type
        if self.width_spin is not None:
            # Regular road lane - save start width
            self.lane.width = self.width_spin.value()
            # Save end width if variable width is enabled
            if self.variable_width_checkbox is not None and self.width_end_spin is not None:
                if self.variable_width_checkbox.isChecked():
                    self.lane.width_end = self.width_end_spin.value()
                else:
                    self.lane.width_end = None  # Constant width
        elif self.width_start_spin is not None and self.width_end_spin is not None and self.connecting_road is not None:
            # Connecting road driving lane - save per-lane width
            width_start = self.width_start_spin.value()
            width_end = self.width_end_spin.value()
            self.lane.width = width_start
            self.lane.width_end = width_end if abs(width_end - width_start) > 0.001 else None

        # Update access restrictions (for path lanes)
        access_restrictions = []
        if self.bicycle_access_checkbox.isChecked():
            access_restrictions.append('bicycle')
        if self.pedestrian_access_checkbox.isChecked():
            access_restrictions.append('pedestrian')
        self.lane.access_restrictions = access_restrictions

        # Update junction connections (connecting road / connecting lane)
        for lane_connection, cr_combo, lane_combo in getattr(self, '_connection_rows', []):
            if (lane_connection.connecting_road_id != cr_combo.currentData()
                    or lane_connection.connecting_lane_id != lane_combo.currentData()):
                self.junction_connections_changed = True
            lane_connection.connecting_road_id = cr_combo.currentData()
            lane_connection.connecting_lane_id = lane_combo.currentData()

        # Update road attachments (connecting road lane → from/to road lanes)
        for lane_connection, from_combo, to_combo in getattr(self, '_attachment_rows', []):
            if (lane_connection.from_lane_id != from_combo.currentData()
                    or lane_connection.to_lane_id != to_combo.currentData()):
                self.junction_connections_changed = True
            lane_connection.from_lane_id = from_combo.currentData()
            lane_connection.to_lane_id = to_combo.currentData()

        # Update advanced properties (if available - not for connecting road lanes)
        if hasattr(self, 'width_b_spin'):
            self.lane.width_b = self.width_b_spin.value()
            self.lane.width_c = self.width_c_spin.value()
            self.lane.width_d = self.width_d_spin.value()

            # Speed limit - store in the selected unit
            speed_val = self.speed_limit_spin.value()
            if speed_val > 0:
                self.lane.speed_limit = float(speed_val)
                self.lane.speed_limit_unit = self.speed_unit_combo.currentData()
            else:
                self.lane.speed_limit = None  # Inherit from road

            # Update V1.8 attributes
            self.lane.direction = self.direction_combo.currentData()
            self.lane.advisory = self.advisory_combo.currentData()
            self.lane.level = self.level_checkbox.isChecked()

            # Update lane links (0 means None)
            pred_val = self.predecessor_spin.value()
            self.lane.predecessor_id = pred_val if pred_val != 0 else None

            succ_val = self.successor_spin.value()
            self.lane.successor_id = succ_val if succ_val != 0 else None

            # Update materials and heights from tables
            self.lane.materials = self._get_materials_from_table()
            self.lane.heights = self._get_heights_from_table()

        # Update boundary selection (if available)
        if self.project and self.road_id:
            outer_boundary_id = self.outer_boundary_combo.currentData()

            # Store in appropriate field based on lane side
            if self.lane.id < 0:
                # Right lane - outer boundary is on the right
                self.lane.right_boundary_id = outer_boundary_id
                self.lane.left_boundary_id = None  # Inner is centerline or adjacent lane
            else:
                # Left lane - outer boundary is on the left
                self.lane.left_boundary_id = outer_boundary_id
                self.lane.right_boundary_id = None  # Inner is centerline or adjacent lane

            # Set boundary mode based on whether outer boundary is assigned
            from orbit_core.models.lane import BoundaryMode
            if outer_boundary_id:
                self.lane.boundary_mode = BoundaryMode.EXPLICIT
            else:
                self.lane.boundary_mode = BoundaryMode.OFFSET

        super().accept()

    @classmethod
    def edit_lane(cls, lane: Lane, project: Optional[Project] = None, road_id: Optional[str] = None,
                  connecting_road: Optional['Road'] = None, parent=None) -> bool:
        """
        Show dialog to edit a lane's properties.

        Args:
            lane: Lane to edit
            project: Project containing the lane (optional)
            road_id: ID of road containing the lane (optional)
            connecting_road: Road containing the lane (for connecting road lanes)
            parent: Parent widget

        Returns:
            True if properties were modified, False if cancelled
        """
        return cls.show_and_accept(lane, project, road_id, connecting_road, parent=parent)
