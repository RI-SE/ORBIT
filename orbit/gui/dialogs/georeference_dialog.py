"""
Georeferencing dialog for ORBIT.

Allows adding and managing control points for coordinate transformation.
Supports both training (GCP) and validation (GVP) points.
"""

from typing import TYPE_CHECKING, Optional

import numpy as np
from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)

from orbit_core.models import ControlPoint, Project
from orbit_core.utils.logging_config import get_logger

from ..utils.message_helpers import ask_yes_no, show_error, show_info, show_warning
from ..widgets.collapsible_section import CollapsibleSection
from .base_dialog import BaseDialog, InfoIconLabel

if TYPE_CHECKING:
    from orbit.gui.utils.csv_control_point_placer import CSVControlPointPlacer

logger = get_logger(__name__)


class GeoreferenceDialog(BaseDialog):
    """Dialog for managing georeferencing control points."""

    # Signal emitted when user wants to pick a point on the image
    pick_point_requested = pyqtSignal()
    # Signal emitted when control points are modified (added/removed)
    control_points_changed = pyqtSignal()
    # Signal emitted when drone metadata changes (load/clear)
    drone_metadata_changed = pyqtSignal()

    def __init__(self, project: Project, parent=None, verbose: bool = False):
        super().__init__("Georeferencing", parent, min_width=900, min_height=600,
                         scrollable=True)

        self.project = project
        self.verbose = verbose  # Debug output flag
        self.pending_pixel_coords: Optional[tuple] = None
        self.csv_placer_dialog: Optional['CSVControlPointPlacer'] = None  # Track active placer dialog
        self.setup_ui()
        self.load_properties()
        self.update_validation()
        self.update_uncertainty_statistics()

        # Install event filter for auto-select on focus and paste support
        self.longitude_spin.lineEdit().installEventFilter(self)
        self.latitude_spin.lineEdit().installEventFilter(self)

        # Enable context menu (right-click) for copy/paste
        self.longitude_spin.lineEdit().setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        self.latitude_spin.lineEdit().setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

    def setup_ui(self):
        """Setup the dialog UI."""
        min_points = 4 if self.project.transform_method == 'homography' else 3
        method_name = 'Homography' if self.project.transform_method == 'homography' else 'Affine'

        info_widget = InfoIconLabel(
            f"Georeferencing Control Points ({method_name}, {min_points}+ points needed)",
            f"Steps:\n"
            f"1. Click 'Pick Point on Image' to select a location\n"
            f"2. Enter the longitude and latitude for that location\n"
            f"3. Choose 'Training (GCP)' or 'Validation (GVP)'\n"
            f"4. Click 'Add Control Point'\n"
            f"5. Add at least {min_points} training points for transformation\n\n"
            f"GCP = Training points to compute transformation\n"
            f"GVP = Test points to validate accuracy\n"
            f"Change method in Edit → Preferences"
        )
        self.get_main_layout().addWidget(info_widget)

        self._create_control_points_section()
        self._create_add_point_section()
        self._create_drone_log_section()
        self._create_status_section()
        self._create_uncertainty_section()

        self.create_button_box()

    def _create_control_points_section(self):
        """Create the control points table and its buttons."""
        points_group = QGroupBox("Control Points")
        points_layout = QVBoxLayout()

        self.points_table = QTableWidget()
        self.points_table.setColumnCount(6)
        self.points_table.setHorizontalHeaderLabels([
            "Name", "Type", "Pixel X", "Pixel Y", "Longitude", "Latitude"
        ])
        self.points_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.points_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.points_table.itemChanged.connect(self.on_table_item_changed)
        points_layout.addWidget(self.points_table)

        table_button_layout = QHBoxLayout()
        self.remove_point_btn = QPushButton("Remove Selected")
        self.remove_point_btn.clicked.connect(self.remove_selected_point)
        table_button_layout.addWidget(self.remove_point_btn)
        self.clear_all_btn = QPushButton("Clear All")
        self.clear_all_btn.clicked.connect(self.clear_all_points)
        table_button_layout.addWidget(self.clear_all_btn)
        self.import_csv_btn = QPushButton("Import from CSV...")
        self.import_csv_btn.clicked.connect(self.import_from_csv)
        table_button_layout.addWidget(self.import_csv_btn)
        self.import_georef_btn = QPushButton("Import from Georef...")
        self.import_georef_btn.clicked.connect(self.import_from_georef)
        table_button_layout.addWidget(self.import_georef_btn)
        table_button_layout.addStretch()
        points_layout.addLayout(table_button_layout)

        points_group.setLayout(points_layout)
        self.get_main_layout().addWidget(points_group)

    def _create_add_point_section(self):
        """Create the add-new-control-point form."""
        add_group = QGroupBox("Add New Control Point")
        add_layout = QFormLayout()

        pick_layout = QHBoxLayout()
        self.pick_point_btn = QPushButton("Pick Point on Image")
        self.pick_point_btn.clicked.connect(self.request_pick_point)
        pick_layout.addWidget(self.pick_point_btn)
        self.picked_coords_label = QLabel("No point selected")
        pick_layout.addWidget(self.picked_coords_label)
        pick_layout.addStretch()
        add_layout.addRow("Image Location:", pick_layout)

        self.longitude_spin = QDoubleSpinBox()
        self.longitude_spin.setRange(-180.0, 180.0)
        self.longitude_spin.setDecimals(10)
        self.longitude_spin.setSingleStep(0.0000001)
        self.longitude_spin.setSuffix(" °")
        self.longitude_spin.setKeyboardTracking(True)
        self.longitude_spin.setToolTip("Click to select, then paste from clipboard (Ctrl+V)")
        add_layout.addRow("Longitude:", self.longitude_spin)

        self.latitude_spin = QDoubleSpinBox()
        self.latitude_spin.setRange(-90.0, 90.0)
        self.latitude_spin.setDecimals(10)
        self.latitude_spin.setSingleStep(0.0000001)
        self.latitude_spin.setSuffix(" °")
        self.latitude_spin.setKeyboardTracking(True)
        self.latitude_spin.setToolTip("Click to select, then paste from clipboard (Ctrl+V)")
        add_layout.addRow("Latitude:", self.latitude_spin)

        self.validation_check = QCheckBox("Use for validation only (GVP)")
        self.validation_check.setToolTip(
            "GCP (unchecked): Training point used to compute transformation\n"
            "GVP (checked): Validation point used to test accuracy"
        )
        add_layout.addRow("Point Type:", self.validation_check)

        self.add_point_btn = QPushButton("Add Control Point")
        self.add_point_btn.clicked.connect(self.add_control_point)
        self.add_point_btn.setEnabled(False)
        add_layout.addRow("", self.add_point_btn)

        add_group.setLayout(add_layout)
        self.get_main_layout().addWidget(add_group)

    def _create_drone_log_section(self):
        """Create the drone-assisted georeferencing section."""
        drone_group = QGroupBox()
        drone_layout = QVBoxLayout()

        self.drone_status_label = QLabel("Drone log: Not loaded")
        drone_layout.addWidget(self.drone_status_label)

        btn_row = QHBoxLayout()
        self.load_drone_log_btn = QPushButton("Load Drone Log (video_stats.json)…")
        self.load_drone_log_btn.clicked.connect(self._load_drone_log)
        btn_row.addWidget(self.load_drone_log_btn)

        self.clear_drone_log_btn = QPushButton("Clear")
        self.clear_drone_log_btn.clicked.connect(self._clear_drone_log)
        self.clear_drone_log_btn.setEnabled(self.project.drone_metadata is not None)
        btn_row.addWidget(self.clear_drone_log_btn)
        btn_row.addStretch()
        drone_layout.addLayout(btn_row)

        self.heading_validation_label = QLabel()
        self.heading_validation_label.setVisible(False)
        drone_layout.addWidget(self.heading_validation_label)

        drone_group.setLayout(drone_layout)
        self.drone_section = CollapsibleSection(
            "Drone-Assisted Georeferencing (optional)",
            expanded=self.project.drone_metadata is not None,
        )
        self.drone_section.content_layout.addWidget(drone_group)
        self.get_main_layout().addWidget(self.drone_section)

        self._refresh_drone_status()

    def _refresh_drone_status(self):
        """Update the drone log status label and heading validation line."""
        md = self.project.drone_metadata
        if md is None:
            self.drone_status_label.setText("Drone log: Not loaded")
            self.clear_drone_log_btn.setEnabled(False)
            self.heading_validation_label.setVisible(False)
            return

        drone_str = md.drone_type or "Unknown drone"
        hfov_str = f" | HFOV: {md.hfov_deg:.1f}°" if md.hfov_deg is not None else " | HFOV: from GCPs"
        self.drone_status_label.setText(
            f"Drone log: {drone_str} ({md.lens_type}) | "
            f"Alt: {md.alt_agl:.1f} m | "
            f"Heading: {md.gimbal_yaw:.1f}° | "
            f"Pitch: {md.gimbal_pitch:.1f}°"
            f"{hfov_str}"
        )
        self.clear_drone_log_btn.setEnabled(True)

        # Always show heading info (declination always computable; GCP refinement shown when available)
        self._update_heading_validation()

    def _update_heading_validation(self):
        """Run heading estimation from GCPs and display the result."""
        try:
            from orbit_core.utils.camera_model import DroneCameraModel

            md = self.project.drone_metadata
            if md is None:
                return

            if self.parent() and self.parent().image_view and self.parent().image_view.image_item:
                px = self.parent().image_view.image_item.pixmap()
                image_width, image_height = px.width(), px.height()
            else:
                self.heading_validation_label.setVisible(False)
                return

            training_points = [cp for cp in self.project.control_points if not cp.is_validation]
            model = DroneCameraModel(
                metadata=md,
                image_width=image_width,
                image_height=image_height,
                control_points=training_points if len(training_points) >= 2 else None,
            )
            decl = model.declination_deg
            refine = model.yaw_refinement_deg
            effective = model.effective_yaw
            ok = "✓" if abs(refine) < 5 else "⚠"
            parts = [
                f"Log heading: {md.gimbal_yaw:.1f}°",
                f"Declination: {decl:+.1f}°",
            ]
            if len(training_points) >= 2:
                parts.append(f"GCP refinement: {refine:+.1f}°")
            parts.append(f"Effective: {effective:.1f}°")
            self.heading_validation_label.setText(f"{ok} " + " | ".join(parts))
            self.heading_validation_label.setVisible(True)
        except Exception as e:
            logger.debug(f"Heading validation failed: {e}")
            self.heading_validation_label.setVisible(False)

    def _load_drone_log(self):
        """Load a video_stats.json file and store drone metadata in project."""
        import json

        path, _ = QFileDialog.getOpenFileName(
            self, "Load Drone Log", "", "Video Stats JSON (*.json);;All Files (*)"
        )
        if not path:
            return
        try:
            with open(path, encoding='utf-8') as f:
                stats = json.load(f)
            from orbit_core.models.project import DroneMetadata
            self.project.drone_metadata = DroneMetadata.from_video_stats(stats)
            self._refresh_drone_status()
            self.drone_metadata_changed.emit()
        except Exception as e:
            show_error(self, f"Failed to load drone log:\n{e}", "Load Error")

    def _clear_drone_log(self):
        """Remove drone metadata from project."""
        self.project.drone_metadata = None
        self._refresh_drone_status()
        self.drone_metadata_changed.emit()

    def _create_status_section(self):
        """Create the status and validation section."""
        status_group = QGroupBox("Status and Validation")
        status_layout = QVBoxLayout()

        self.status_label = QLabel()
        status_layout.addWidget(self.status_label)

        self.validation_text = QTextEdit()
        self.validation_text.setReadOnly(True)
        self.validation_text.setMaximumHeight(150)
        font = QFont("Monospace")
        font.setStyleHint(QFont.StyleHint.TypeWriter)
        self.validation_text.setFont(font)
        status_layout.addWidget(self.validation_text)

        gcp_analysis_layout = QHBoxLayout()
        self.analyze_gcp_btn = QPushButton("Analyze GCPs")
        self.analyze_gcp_btn.setToolTip(
            "Detailed analysis of control point quality:\n"
            "• Outlier detection (z-score)\n"
            "• Spatial error patterns (X, Y, radial correlation)\n"
            "• Leave-one-out testing to identify problematic points"
        )
        self.analyze_gcp_btn.clicked.connect(self.show_gcp_analysis)
        self.analyze_gcp_btn.setEnabled(False)
        gcp_analysis_layout.addWidget(self.analyze_gcp_btn)
        gcp_analysis_layout.addStretch()
        status_layout.addLayout(gcp_analysis_layout)

        status_group.setLayout(status_layout)
        self.get_main_layout().addWidget(status_group)

    def _create_uncertainty_section(self):
        """Create the uncertainty analysis section."""
        uncertainty_group = QGroupBox()
        uncertainty_layout = QVBoxLayout()

        self.uncertainty_text = QTextEdit()
        self.uncertainty_text.setReadOnly(True)
        self.uncertainty_text.setMaximumHeight(150)
        uncertainty_layout.addWidget(self.uncertainty_text)

        params_layout = self._create_uncertainty_params_layout()
        uncertainty_layout.addLayout(params_layout)

        analysis_button_layout = QHBoxLayout()

        self.compute_monte_carlo_btn = QPushButton("Compute Uncertainty (Monte Carlo)")
        self.compute_monte_carlo_btn.setToolTip(
            "Run Monte Carlo analysis with measurement error (200 iterations)\n"
            "Configure parameters above before running\n"
            "Results are cached for fast queries"
        )
        self.compute_monte_carlo_btn.clicked.connect(self.run_monte_carlo_analysis)
        analysis_button_layout.addWidget(self.compute_monte_carlo_btn)

        self.analyze_uncertainty_btn = QPushButton("Bootstrap Analysis")
        self.analyze_uncertainty_btn.setToolTip(
            "Alternative: Bootstrap resampling (200 iterations)\n"
            "Resamples GCPs with replacement to estimate uncertainty"
        )
        self.analyze_uncertainty_btn.clicked.connect(self.run_bootstrap_analysis)
        analysis_button_layout.addWidget(self.analyze_uncertainty_btn)

        self.suggest_gcp_btn = QPushButton("Suggest GCP Locations")
        self.suggest_gcp_btn.setToolTip(
            "Analyze uncertainty and suggest where to add control points\n"
            "Identifies high-uncertainty areas that would benefit from GCPs"
        )
        self.suggest_gcp_btn.clicked.connect(self.suggest_gcp_locations)
        self.suggest_gcp_btn.setEnabled(False)
        analysis_button_layout.addWidget(self.suggest_gcp_btn)

        analysis_button_layout.addStretch()
        uncertainty_layout.addLayout(analysis_button_layout)

        self.analysis_progress = QProgressBar()
        self.analysis_progress.hide()
        uncertainty_layout.addWidget(self.analysis_progress)

        uncertainty_group.setLayout(uncertainty_layout)
        self.uncertainty_section = CollapsibleSection("Uncertainty Analysis")
        self.uncertainty_section.content_layout.addWidget(uncertainty_group)
        self.get_main_layout().addWidget(self.uncertainty_section)

    def _create_uncertainty_params_layout(self):
        """Create the uncertainty parameter spinboxes layout."""
        params_layout = QHBoxLayout()

        params_layout.addWidget(QLabel("Measurement error (σ pixels):"))
        self.sigma_pixels_spin = QDoubleSpinBox()
        self.sigma_pixels_spin.setRange(0.1, 5.0)
        self.sigma_pixels_spin.setSingleStep(0.1)
        self.sigma_pixels_spin.setDecimals(1)
        self.sigma_pixels_spin.setValue(self.project.mc_sigma_pixels)
        self.sigma_pixels_spin.setToolTip(
            "Standard deviation of measurement error in pixels\n"
            "Typical: 1.0-2.0 px for manual digitization\n"
            "Lower for careful work, higher for rough annotation"
        )
        self.sigma_pixels_spin.valueChanged.connect(self.on_parameter_changed)
        params_layout.addWidget(self.sigma_pixels_spin)
        params_layout.addSpacing(20)

        params_layout.addWidget(QLabel("Baseline uncertainty (m):"))
        self.baseline_uncertainty_spin = QDoubleSpinBox()
        self.baseline_uncertainty_spin.setRange(0.01, 0.5)
        self.baseline_uncertainty_spin.setSingleStep(0.01)
        self.baseline_uncertainty_spin.setDecimals(2)
        self.baseline_uncertainty_spin.setValue(self.project.baseline_uncertainty_m)
        self.baseline_uncertainty_spin.setToolTip(
            "Minimum expected position uncertainty in meters\n"
            "Accounts for measurement, digitization, and transformation errors\n"
            "Typical: 0.03-0.10m depending on image resolution and scale"
        )
        self.baseline_uncertainty_spin.valueChanged.connect(self.on_parameter_changed)
        params_layout.addWidget(self.baseline_uncertainty_spin)
        params_layout.addSpacing(20)

        params_layout.addWidget(QLabel("GCP suggestion threshold (m):"))
        self.gcp_threshold_spin = QDoubleSpinBox()
        self.gcp_threshold_spin.setRange(0.05, 1.0)
        self.gcp_threshold_spin.setSingleStep(0.05)
        self.gcp_threshold_spin.setDecimals(2)
        self.gcp_threshold_spin.setValue(self.project.gcp_suggestion_threshold)
        self.gcp_threshold_spin.setToolTip(
            "Minimum uncertainty for GCP suggestions\n"
            "Lower value = suggest more locations\n"
            "Higher value = suggest only worst areas\n"
            "Typical: 0.15-0.30m depending on your accuracy needs"
        )
        self.gcp_threshold_spin.valueChanged.connect(self.on_parameter_changed)
        params_layout.addWidget(self.gcp_threshold_spin)
        params_layout.addStretch()

        return params_layout

    def load_properties(self):
        """Load properties (control points) into the dialog."""
        self.load_control_points()

    def load_control_points(self):
        """Load control points from project into table."""
        # Block signals to prevent triggering validation on every row add
        self.points_table.blockSignals(True)

        self.points_table.setRowCount(0)
        for i, cp in enumerate(self.project.control_points):
            self.add_point_to_table(cp, i)

        self.points_table.blockSignals(False)
        self.update_status()

    def add_point_to_table(self, cp: ControlPoint, index: int):
        """Add a control point to the table."""
        row = self.points_table.rowCount()
        self.points_table.insertRow(row)

        name = cp.name if cp.name else f"CP{index + 1}"
        self.points_table.setItem(row, 0, QTableWidgetItem(name))

        # Type column with combo box
        type_combo = QComboBox()
        type_combo.addItem("Training (GCP)", False)
        type_combo.addItem("Validation (GVP)", True)
        type_combo.setCurrentIndex(1 if cp.is_validation else 0)
        type_combo.currentIndexChanged.connect(lambda: self.on_type_changed(row))
        self.points_table.setCellWidget(row, 1, type_combo)

        self.points_table.setItem(row, 2, QTableWidgetItem(f"{cp.pixel_x:.1f}"))
        self.points_table.setItem(row, 3, QTableWidgetItem(f"{cp.pixel_y:.1f}"))
        self.points_table.setItem(row, 4, QTableWidgetItem(f"{cp.longitude:.10f}"))
        self.points_table.setItem(row, 5, QTableWidgetItem(f"{cp.latitude:.10f}"))

    def on_type_changed(self, row: int):
        """Handle change in point type (GCP/GVP)."""
        if row < len(self.project.control_points):
            type_combo = self.points_table.cellWidget(row, 1)
            if type_combo:
                is_validation = type_combo.currentData()
                self.project.control_points[row].is_validation = is_validation
                self.update_validation()
                self.update_uncertainty_statistics()
                self.control_points_changed.emit()

    def on_table_item_changed(self, item: QTableWidgetItem):
        """Handle changes to table items (like editing name)."""
        # Currently we don't allow editing other fields, but could extend this
        pass

    def request_pick_point(self):
        """Request picking a point on the image."""
        self.pick_point_requested.emit()
        self.pick_point_btn.setText("Click on image...")
        self.pick_point_btn.setEnabled(False)

    def set_picked_point(self, x: float, y: float, zoom: Optional[float] = None):
        """Set the picked point coordinates and the image-view zoom they were picked at."""
        # If CSV placer dialog is active, route to it
        if self.csv_placer_dialog:
            self.csv_placer_dialog.set_picked_point(x, y, zoom=zoom)
            return

        # Otherwise, use normal workflow
        self.pending_pixel_coords = (x, y)
        self.pending_pick_zoom = zoom
        self.picked_coords_label.setText(f"({x:.1f}, {y:.1f})")
        self.pick_point_btn.setText("Pick Point on Image")
        self.pick_point_btn.setEnabled(True)
        self.add_point_btn.setEnabled(True)

    def add_control_point(self):
        """Add a control point to the project."""
        if not self.pending_pixel_coords:
            show_warning(self, "Please pick a point on the image first.", "No Point Selected")
            return

        # Create control point
        cp = ControlPoint(
            pixel_x=self.pending_pixel_coords[0],
            pixel_y=self.pending_pixel_coords[1],
            longitude=self.longitude_spin.value(),
            latitude=self.latitude_spin.value(),
            name=f"CP{len(self.project.control_points) + 1}",
            is_validation=self.validation_check.isChecked(),
            pick_zoom=getattr(self, 'pending_pick_zoom', None),
            pixel_clicked=list(self.pending_pixel_coords),
        )

        # Add to project
        self.project.add_control_point(cp)

        # Add to table
        self.add_point_to_table(cp, len(self.project.control_points) - 1)

        # Reset form
        self.pending_pixel_coords = None
        self.picked_coords_label.setText("No point selected")
        self.add_point_btn.setEnabled(False)
        self.longitude_spin.setValue(0.0)
        self.latitude_spin.setValue(0.0)
        self.validation_check.setChecked(False)

        self.update_status()
        self.update_validation()
        self.update_uncertainty_statistics()

        # Emit signal to notify that control points changed
        self.control_points_changed.emit()

    def remove_selected_point(self):
        """Remove the selected control point."""
        current_row = self.points_table.currentRow()
        if current_row >= 0:
            # Remove from project
            self.project.remove_control_point(current_row)

            # Reload to update names and indices
            self.load_control_points()
            self.update_validation()
            self.update_uncertainty_statistics()

            # Emit signal to notify that control points changed
            self.control_points_changed.emit()

    def eventFilter(self, obj, event):
        """Event filter to auto-select text on focus and handle paste operations."""
        if event.type() == QEvent.Type.FocusIn:
            # When the line edit receives focus, select all text
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, obj.selectAll)

        elif event.type() == QEvent.Type.KeyPress:
            # Handle Ctrl+V for paste
            from PyQt6.QtGui import QKeySequence
            from PyQt6.QtWidgets import QApplication

            if event.matches(QKeySequence.StandardKey.Paste):
                # Get clipboard content
                clipboard = QApplication.clipboard()
                text = clipboard.text().strip()

                # Try to parse as a number (handle various formats)
                try:
                    # Remove common non-numeric characters
                    text = text.replace('°', '').replace(' ', '').replace(',', '.')
                    value = float(text)

                    # Determine which spinbox this is and set the value
                    if obj == self.longitude_spin.lineEdit():
                        # Clamp to valid range
                        value = max(-180.0, min(180.0, value))
                        self.longitude_spin.setValue(value)
                    elif obj == self.latitude_spin.lineEdit():
                        # Clamp to valid range
                        value = max(-90.0, min(90.0, value))
                        self.latitude_spin.setValue(value)

                    return True  # Event handled
                except (ValueError, AttributeError):
                    # If parsing fails, let the default handler try
                    pass

        return super().eventFilter(obj, event)

    def clear_all_points(self):
        """Clear all control points."""
        if ask_yes_no(self, "Are you sure you want to remove all control points?", "Clear All"):
            self.project.control_points.clear()
            self.load_control_points()
            self.update_validation()

            # Emit signal to notify that control points changed
            self.control_points_changed.emit()

    def update_status(self):
        """Update the status label."""
        # Count training vs validation points
        training_points = [cp for cp in self.project.control_points if not cp.is_validation]
        validation_points = [cp for cp in self.project.control_points if cp.is_validation]

        training_count = len(training_points)
        validation_count = len(validation_points)

        # Determine minimum required based on method
        min_required = 4 if self.project.transform_method == 'homography' else 3

        if training_count < min_required:
            self.status_label.setText(
                f"<b>Status:</b> {training_count} training (GCP), {validation_count} validation (GVP) points. "
                f"Need {min_required - training_count} more training points for {self.project.transform_method}."
            )
            self.status_label.setStyleSheet("color: orange;")
        else:
            self.status_label.setText(
                f"<b>Status:</b> {training_count} training (GCP), {validation_count} validation (GVP) points. "
                f"Georeferencing is ready!"
            )
            self.status_label.setStyleSheet("color: green;")

    def update_validation(self):
        """Compute and display validation results."""
        from orbit_core.utils import create_transformer

        # Count training points
        training_points = [cp for cp in self.project.control_points if not cp.is_validation]
        validation_points = [cp for cp in self.project.control_points if cp.is_validation]

        # Determine minimum required
        min_required = 4 if self.project.transform_method == 'homography' else 3
        if self.project.transform_method == 'drone_assisted':
            min_required = 0  # drone-assisted works with 0 GCPs (but GCPs improve focal length)

        if self.project.transform_method == 'drone_assisted' and self.project.drone_metadata is None:
            self.validation_text.setText(
                "Drone-assisted mode requires a drone log. Load one in the Drone Log section above."
            )
            self.project.georef_validation = {}
            return

        if self.project.transform_method != 'drone_assisted' and len(training_points) < min_required:
            self.validation_text.setText("Insufficient training points for validation.")
            self.project.georef_validation = {}
            self.analyze_gcp_btn.setEnabled(False)
            return

        # Enable GCP analysis button when we have enough training points
        self.analyze_gcp_btn.setEnabled(len(training_points) >= 4)

        # Create transformer
        transformer = create_transformer(
            self.project.control_points,
            self.project.transform_method,
            use_validation=True,
            drone_metadata=self.project.drone_metadata,
        )

        if not transformer:
            self.validation_text.setText("Failed to create transformer.")
            self.project.georef_validation = {}
            return

        # Update heading cross-check if drone mode
        if self.project.drone_metadata is not None:
            self._update_heading_validation()

        # Build validation report
        report = []
        report.append("=" * 60)
        report.append(f"GEOREFERENCING VALIDATION - {self.project.transform_method.upper()}")
        report.append("=" * 60)
        report.append("")

        # Reprojection error (GCPs)
        if transformer.reprojection_error:
            err = transformer.reprojection_error
            report.append("REPROJECTION ERROR (Training Points - GCPs):")
            report.append(f"  RMSE:       {err['rmse_pixels']:.2f} px  |  {err['rmse_meters']:.3f} m")
            report.append(f"  Mean Error: {err['mean_error_pixels']:.2f} px  |  {err['mean_error_meters']:.3f} m")
            report.append(f"  Max Error:  {err['max_error_pixels']:.2f} px  |  {err['max_error_meters']:.3f} m")
            report.append("")

            if err['per_point_errors']:
                report.append("  Per-point errors:")
                for pe in err['per_point_errors']:
                    report.append(f"    {pe['name']}: {pe['error_pixels']:.2f} px  |  {pe['error_meters']:.3f} m")
                report.append("")

        # Validation error (GVPs)
        if len(validation_points) > 0 and transformer.validation_error:
            err = transformer.validation_error
            report.append("VALIDATION ERROR (Validation Points - GVPs):")
            report.append(f"  RMSE:       {err['rmse_pixels']:.2f} px  |  {err['rmse_meters']:.3f} m")
            report.append(f"  Mean Error: {err['mean_error_pixels']:.2f} px  |  {err['mean_error_meters']:.3f} m")
            report.append(f"  Max Error:  {err['max_error_pixels']:.2f} px  |  {err['max_error_meters']:.3f} m")
            report.append("")

            if err['per_point_errors']:
                report.append("  Per-point errors:")
                for pe in err['per_point_errors']:
                    report.append(f"    {pe['name']}: {pe['error_pixels']:.2f} px  |  {pe['error_meters']:.3f} m")
                report.append("")
        elif len(validation_points) == 0:
            report.append("VALIDATION ERROR: No validation points defined.")
            report.append("  Tip: Mark some points as 'Validation (GVP)' to test accuracy.")
            report.append("")

        # Scale info
        scale_x, scale_y = transformer.get_scale_factor()
        report.append("SCALE FACTORS:")
        report.append(f"  X: {scale_x * 100:.2f} cm/px  |  Y: {scale_y * 100:.2f} cm/px")
        report.append("")

        # GCP quality analysis summary
        if len(training_points) >= 4:
            from orbit_core.utils.gcp_analyzer import analyze_control_points
            analysis = analyze_control_points(transformer)
            if analysis:
                report.append("GCP QUALITY ANALYSIS:")
                if analysis.outlier_count > 0:
                    report.append(f"  ⚠ OUTLIERS: {analysis.outlier_count} point(s) detected")
                    for name in analysis.outlier_names[:3]:  # Show first 3
                        report.append(f"     - {name}")
                    if len(analysis.outlier_names) > 3:
                        report.append(f"     ... and {len(analysis.outlier_names) - 3} more")
                else:
                    report.append("  No statistical outliers detected")

                if analysis.has_x_pattern or analysis.has_y_pattern or analysis.has_radial_pattern:
                    report.append("  Spatial patterns detected:")
                    if analysis.has_x_pattern:
                        report.append(f"     X-correlation: {analysis.x_correlation:.2f}")
                    if analysis.has_y_pattern:
                        report.append(f"     Y-correlation: {analysis.y_correlation:.2f}")
                    if analysis.has_radial_pattern:
                        report.append(f"     Radial: {analysis.radial_correlation:.2f}")

                # Show top recommendation
                if analysis.recommendations:
                    report.append("")
                    report.append("  Tip: " + analysis.recommendations[0][:60] + "...")
                report.append("")
                report.append("  → Click 'Analyze GCPs' for detailed analysis")

        report.append("=" * 60)

        self.validation_text.setText("\n".join(report))

        # Store validation results in project
        self.project.georef_validation = {
            'transform_method': self.project.transform_method,
            'reprojection_error': transformer.reprojection_error if transformer.reprojection_error else {},
            'validation_error': transformer.validation_error if transformer.validation_error else {},
            'scale_factors': {'x': scale_x, 'y': scale_y},
            'num_training_points': len(training_points),
            'num_validation_points': len(validation_points)
        }

    def import_from_csv(self):
        """Open CSV import dialog."""
        from .csv_import_dialog import CSVImportDialog

        # Open CSV import dialog
        csv_dialog = CSVImportDialog(self.project, self)

        # Connect to completion signals
        csv_dialog.accepted.connect(lambda: self.on_csv_import_complete(csv_dialog))
        csv_dialog.rejected.connect(self.on_csv_import_cancelled)

        # Show non-modally to allow point picking
        csv_dialog.show()

    def on_csv_import_complete(self, csv_dialog):
        """Handle completion of CSV import dialog."""
        # Points were imported, reload table
        self.load_control_points()
        self.update_status()
        self.update_validation()

        # Emit signal to notify that control points changed
        self.control_points_changed.emit()

        # Clear placer dialog reference when done
        self.csv_placer_dialog = None

    def on_csv_import_cancelled(self):
        """Handle cancellation of CSV import dialog."""
        # Clear placer dialog reference when cancelled
        self.csv_placer_dialog = None

    def import_from_georef(self):
        """Import control points from a .georef file, replacing existing points."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Georef File",
            "",
            "Georef Files (*_georef.json *.georef);;JSON Files (*.json);;All Files (*)",
        )
        if not path:
            return

        try:
            import json
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw_points = data.get("control_points", [])
        except Exception as e:
            show_error(self, f"Failed to load georef file:\n{e}", "Import Error")
            return

        if not raw_points:
            show_warning(self, "The georef file contains no control points.", "Import Warning")
            return

        # from_dict also takes the optional quality fields (altitude, sigma, ...) of newer exports
        new_points = [ControlPoint.from_dict({"name": "", **cp}) for cp in raw_points]

        self.project.control_points.clear()
        self.project.control_points.extend(new_points)

        self.load_control_points()
        self.update_status()
        self.update_validation()
        self.control_points_changed.emit()

        show_info(
            self,
            f"Imported {len(new_points)} control point(s) from georef file.\n"
            "Drag the markers on the image to adjust their pixel positions.",
            "Import Complete",
        )

    def update_uncertainty_statistics(self):
        """Display uncertainty statistics based on current control points."""
        training_points = [cp for cp in self.project.control_points if not cp.is_validation]
        min_required = 4 if self.project.transform_method == 'homography' else 3

        if len(training_points) < min_required:
            self.uncertainty_text.setPlainText(
                f"Add at least {min_required} training points (GCPs) to see uncertainty analysis."
            )
            self.analyze_uncertainty_btn.setEnabled(False)
            self.compute_monte_carlo_btn.setEnabled(False)
            return

        # Enable analysis buttons
        self.analyze_uncertainty_btn.setEnabled(True)
        self.compute_monte_carlo_btn.setEnabled(True)

        try:
            from orbit_core.utils import create_transformer
            from orbit_core.utils.uncertainty_estimator import UncertaintyEstimator

            # Get image dimensions
            parent_window = self.parent()
            if not hasattr(parent_window, 'image_view') or not parent_window.image_view.image_item:
                self.uncertainty_text.setPlainText("Load an image to see uncertainty analysis.")
                return

            pixmap = parent_window.image_view.image_item.pixmap()
            image_width = pixmap.width()
            image_height = pixmap.height()

            # Create transformer
            transformer = create_transformer(
            self.project.control_points,
            self.project.transform_method,
            use_validation=True,
        )

            if not transformer:
                self.uncertainty_text.setPlainText("Failed to create transformation.")
                return

            # Create uncertainty estimator
            estimator = UncertaintyEstimator(transformer, image_width, image_height,
                                            baseline_uncertainty=self.project.baseline_uncertainty_m)

            # Build report
            report = []

            # Check if cache exists
            if not self.project.uncertainty_grid_cache:
                # No cache - show message only
                report.append("Status: No Monte Carlo cache")
                report.append("")
                report.append("Click 'Compute Uncertainty (Monte Carlo)' to:")
                report.append("  • Run 200 iterations with ±1.5px measurement error")
                report.append("  • Generate uncertainty estimates across the image")
                report.append("  • Cache results for fast queries")
                report.append("")
                report.append("This will take 10-30 seconds depending on image size.")
                self.uncertainty_text.setPlainText("\n".join(report))
                self.suggest_gcp_btn.setEnabled(False)  # Disable until analysis run
                return

            # Load cached grid
            estimator._cached_grid = np.array(self.project.uncertainty_grid_cache)
            self.suggest_gcp_btn.setEnabled(True)  # Enable suggestions with cache

            # Get statistics from cache
            stats = estimator.get_uncertainty_statistics()

            # Cache status
            report.append("Status: Monte Carlo cache available ✓")
            if self.project.uncertainty_last_computed:
                from datetime import datetime
                try:
                    computed = datetime.fromisoformat(self.project.uncertainty_last_computed)
                    report.append(f"Computed: {computed.strftime('%Y-%m-%d %H:%M')}")
                except (ValueError, TypeError) as e:
                    logger.debug(f"Failed to parse uncertainty timestamp: {e}")
            report.append("")

            report.append("Position Uncertainty:")
            report.append(f"  Mean: {stats['mean']:.2f} m")
            report.append(f"  Median: {stats['median']:.2f} m")
            report.append(f"  Maximum: {stats['max']:.2f} m")
            report.append(f"  90th percentile: {stats['p90']:.2f} m")
            report.append("")
            report.append("Coverage:")
            report.append(f"  {stats['coverage'][0.1]*100:.0f}% of image within 0.1m (excellent)")
            report.append(f"  {stats['coverage'][0.2]*100:.0f}% of image within 0.2m (good)")
            report.append(f"  {stats['coverage'][0.4]*100:.0f}% of image within 0.4m (acceptable)")

            # Add calibration quality if validation points exist
            validation_points = [cp for cp in self.project.control_points if cp.is_validation]
            if len(validation_points) >= 2:
                cal_quality = estimator.calibrate_from_validation_points()
                report.append("")
                report.append(f"Model calibration quality: {cal_quality:.2f} (based on {len(validation_points)} GVPs)")

            self.uncertainty_text.setPlainText("\n".join(report))

        except Exception as e:
            self.uncertainty_text.setPlainText(f"Error computing uncertainty: {str(e)}")

    def run_bootstrap_analysis(self):
        """Run detailed bootstrap uncertainty analysis in background."""
        training_points = [cp for cp in self.project.control_points if not cp.is_validation]
        min_required = 4 if self.project.transform_method == 'homography' else 3

        if len(training_points) < min_required:
            show_warning(
                self,
                f"Need at least {min_required} training points "
                f"(GCPs) for bootstrap analysis.",
                "Not Enough Points",
            )
            return

        try:
            from orbit_core.utils import create_transformer
            from orbit_core.utils.uncertainty_estimator import UncertaintyEstimator

            # Get image dimensions
            parent_window = self.parent()
            if not hasattr(parent_window, 'image_view') or not parent_window.image_view.image_item:
                show_warning(self, "Load an image first.", "No Image")
                return

            pixmap = parent_window.image_view.image_item.pixmap()
            image_width = pixmap.width()
            image_height = pixmap.height()

            # Create transformer
            transformer = create_transformer(
            self.project.control_points,
            self.project.transform_method,
            use_validation=True,
        )

            if not transformer:
                show_warning(self, "Failed to create transformation.", "Transform Error")
                return

            # Create estimator
            estimator = UncertaintyEstimator(transformer, image_width, image_height,
                                            baseline_uncertainty=self.project.baseline_uncertainty_m)

            # Show progress bar
            self.analysis_progress.show()
            self.analysis_progress.setValue(0)
            self.analyze_uncertainty_btn.setEnabled(False)
            self.compute_monte_carlo_btn.setEnabled(False)

            # Progress callback
            def progress_callback(percent):
                self.analysis_progress.setValue(percent)
                QApplication.processEvents()  # Allow UI to update

            # Run bootstrap analysis (200 iterations)
            detailed_grid = estimator.run_bootstrap_analysis(
                n_iterations=200,
                progress_callback=progress_callback
            )

            # Store in project
            self.project.uncertainty_bootstrap_grid = detailed_grid.tolist()

            # Update overlay if active
            if hasattr(parent_window, 'uncertainty_overlay') and parent_window.image_view.uncertainty_overlay:
                # Recreate overlay with updated data
                parent_window.set_uncertainty_overlay('position')

            # Hide progress and re-enable buttons
            self.analysis_progress.hide()
            self.analyze_uncertainty_btn.setEnabled(True)
            self.compute_monte_carlo_btn.setEnabled(True)
            self.suggest_gcp_btn.setEnabled(True)  # Enable suggestions after analysis

            # Show completion message
            stats = estimator.get_uncertainty_statistics()
            show_info(self, f"Bootstrap analysis complete (200 iterations).\n\n"
                f"Mean uncertainty: {stats['mean']:.2f}m\n"
                f"Maximum: {stats['max']:.2f}m\n"
                f"Coverage: {stats['coverage'][0.2]*100:.0f}% within 0.2m", "Analysis Complete")

        except Exception as e:
            self.analysis_progress.hide()
            self.analyze_uncertainty_btn.setEnabled(True)
            self.compute_monte_carlo_btn.setEnabled(True)
            show_error(self, f"Bootstrap analysis failed: {str(e)}", "Error")

    def run_monte_carlo_analysis(self):
        """Run Monte Carlo uncertainty analysis with measurement error."""
        training_points = [cp for cp in self.project.control_points if not cp.is_validation]
        min_required = 4 if self.project.transform_method == 'homography' else 3

        if len(training_points) < min_required:
            show_warning(
                self,
                f"Need at least {min_required} training points "
                f"(GCPs) for Monte Carlo analysis.",
                "Not Enough Points",
            )
            return

        try:
            from orbit_core.utils import create_transformer
            from orbit_core.utils.uncertainty_estimator import UncertaintyEstimator

            # Get image dimensions
            parent_window = self.parent()
            if not hasattr(parent_window, 'image_view') or not parent_window.image_view.image_item:
                show_warning(self, "Load an image first.", "No Image")
                return

            pixmap = parent_window.image_view.image_item.pixmap()
            image_width = pixmap.width()
            image_height = pixmap.height()

            # Create transformer
            transformer = create_transformer(
            self.project.control_points,
            self.project.transform_method,
            use_validation=True,
        )

            if not transformer:
                show_warning(self, "Failed to create transformation.", "Transform Error")
                return

            # Create estimator
            estimator = UncertaintyEstimator(transformer, image_width, image_height,
                                            baseline_uncertainty=self.project.baseline_uncertainty_m)

            # Show progress bar
            self.analysis_progress.show()
            self.analysis_progress.setValue(0)
            self.analyze_uncertainty_btn.setEnabled(False)
            self.compute_monte_carlo_btn.setEnabled(False)

            # Progress callback
            def progress_callback(percent):
                self.analysis_progress.setValue(percent)
                QApplication.processEvents()  # Allow UI to update

            # Run Monte Carlo analysis with configured parameters
            sigma_pixels = self.project.mc_sigma_pixels
            uncertainty_grid = estimator.compute_uncertainty_monte_carlo(
                n_iterations=200,
                sigma_pixels=sigma_pixels,
                resolution=(50, 50),
                progress_callback=progress_callback
            )

            # Store in project cache
            self.project.uncertainty_grid_cache = uncertainty_grid.tolist()
            self.project.uncertainty_grid_resolution = (50, 50)
            from datetime import datetime
            self.project.uncertainty_last_computed = datetime.now().isoformat()

            # Update statistics display
            self.update_uncertainty_statistics()

            # Update overlay if active
            if hasattr(parent_window, 'image_view') and parent_window.image_view.uncertainty_overlay:
                # Recreate overlay with updated data
                parent_window.set_uncertainty_overlay('position')

            # Hide progress and re-enable buttons
            self.analysis_progress.hide()
            self.analyze_uncertainty_btn.setEnabled(True)
            self.compute_monte_carlo_btn.setEnabled(True)
            self.suggest_gcp_btn.setEnabled(True)  # Enable suggestions after analysis

            # Show completion message
            stats = estimator.get_uncertainty_statistics()
            show_info(self, f"Monte Carlo analysis complete (200 iterations, σ={sigma_pixels:.1f} px).\n\n"
                f"Mean uncertainty: {stats['mean']:.2f}m\n"
                f"Maximum: {stats['max']:.2f}m\n"
                f"Coverage: {stats['coverage'][0.2]*100:.0f}% within 0.2m\n\n"
                f"Results cached for fast queries.", "Analysis Complete")

        except Exception as e:
            self.analysis_progress.hide()
            self.analyze_uncertainty_btn.setEnabled(True)
            self.compute_monte_carlo_btn.setEnabled(True)
            show_error(self, f"Monte Carlo analysis failed: {str(e)}", "Error")

    def on_parameter_changed(self):
        """Handle parameter changes - save to project and invalidate cache."""
        self.project.mc_sigma_pixels = self.sigma_pixels_spin.value()
        self.project.baseline_uncertainty_m = self.baseline_uncertainty_spin.value()
        self.project.gcp_suggestion_threshold = self.gcp_threshold_spin.value()

        # Invalidate cache if MC parameters changed
        # User will need to recompute Monte Carlo with new parameters
        if self.project.uncertainty_grid_cache:
            self.project.invalidate_uncertainty_cache()
            # Update statistics to show cache is invalidated
            self.update_uncertainty_statistics()

    def suggest_gcp_locations(self):
        """Suggest where to add new control points based on uncertainty analysis."""
        try:
            from orbit_core.utils import create_transformer
            from orbit_core.utils.uncertainty_estimator import UncertaintyEstimator

            # Get image dimensions
            parent_window = self.parent()
            if not hasattr(parent_window, 'image_view') or not parent_window.image_view.image_item:
                show_warning(self, "Load an image first.", "No Image")
                return

            pixmap = parent_window.image_view.image_item.pixmap()
            image_width = pixmap.width()
            image_height = pixmap.height()

            # Create transformer
            transformer = create_transformer(
            self.project.control_points,
            self.project.transform_method,
            use_validation=True,
        )

            if not transformer:
                show_warning(self, "Failed to create transformation.", "Transform Error")
                return

            # Create estimator
            estimator = UncertaintyEstimator(transformer, image_width, image_height,
                                            baseline_uncertainty=self.project.baseline_uncertainty_m)

            # Load cached grid if available
            if self.project.uncertainty_grid_cache:
                import numpy as np
                estimator._cached_grid = np.array(self.project.uncertainty_grid_cache)
                if self.verbose:
                    logger.debug("Loaded cached grid shape: %s",
                                 estimator._cached_grid.shape)
                    grid = estimator._cached_grid
                    logger.debug("Cached grid min/max: %.3f / %.3fm",
                                 np.min(grid), np.max(grid))
            else:
                show_warning(
                    self,
                    "Run Monte Carlo or Bootstrap analysis first "
                    "to generate uncertainty estimates.",
                    "No Uncertainty Data",
                )
                return

            # Find suggestions using configured threshold
            threshold = self.project.gcp_suggestion_threshold

            # Debug: Check what's in the grid
            if self.verbose:
                stats = estimator.get_uncertainty_statistics()
                logger.debug("Grid stats - Mean: %.3fm, Max: %.3fm, Min: %s",
                             stats['mean'], stats['max'], stats.get('min', 'N/A'))
                logger.debug("Threshold: %.3fm", threshold)

            suggestions = estimator.find_high_uncertainty_regions(threshold=threshold, verbose=self.verbose)

            if self.verbose:
                logger.debug("Found %d suggestions", len(suggestions))

            if not suggestions:
                show_info(self, f"No high-uncertainty areas found above threshold ({threshold:.2f}m)!\n\n"
                    "Your current control point distribution provides good coverage.\n\n"
                    "To find more suggestions, lower the 'GCP suggestion threshold' parameter above.", "No Suggestions")
                return

            # Build message with suggestions
            stats = estimator.get_uncertainty_statistics()
            message = (
                f"Found {len(suggestions)} high-uncertainty area(s) where adding control points would help:\n"
                f"(Using threshold: {threshold:.2f}m)\n\n"
            )

            for i, (x, y) in enumerate(suggestions, 1):
                # Get uncertainty at this point
                unc = estimator.estimate_position_uncertainty_at_point(x, y)
                message += f"{i}. Pixel ({x:.0f}, {y:.0f}) - Uncertainty: {unc:.2f}m\n"

            message += (
                f"\n"
                f"Current mean uncertainty: {stats['mean']:.2f}m\n"
                f"Current max uncertainty: {stats['max']:.2f}m\n\n"
                f"Recommended action:\n"
                f"1. Enable uncertainty overlay (View → Uncertainty Overlay → Position)\n"
                f"2. Locate the suggested pixel coordinates (shown in red/orange)\n"
                f"3. Add new control points at or near these locations\n"
                f"4. Recompute uncertainty analysis to verify improvement"
            )

            show_info(self, message, "GCP Location Suggestions")

        except Exception as e:
            show_error(self, f"Failed to suggest GCP locations: {str(e)}", "Error")

    def show_gcp_analysis(self):
        """Show detailed GCP quality analysis dialog."""
        from orbit_core.utils import create_transformer
        from orbit_core.utils.gcp_analyzer import analyze_control_points

        training_points = [cp for cp in self.project.control_points if not cp.is_validation]
        if len(training_points) < 4:
            show_warning(self, "Need at least 4 training points for GCP analysis.", "Insufficient Points")
            return

        # Get image dimensions (needed for drone-assisted mode)
        image_width = image_height = 0
        parent_window = self.parent()
        if hasattr(parent_window, 'image_view') and parent_window.image_view.image_item:
            pixmap = parent_window.image_view.image_item.pixmap()
            image_width, image_height = pixmap.width(), pixmap.height()

        # Create transformer
        transformer = create_transformer(
            self.project.control_points,
            self.project.transform_method,
            use_validation=True,
            drone_metadata=self.project.drone_metadata,
            image_width=image_width,
            image_height=image_height,
        )

        if not transformer:
            show_warning(self, "Failed to create transformation for analysis.", "Transform Error")
            return

        # Run analysis
        analysis = analyze_control_points(transformer)
        if not analysis:
            show_warning(self, "Analysis failed - need at least 4 training points.", "Analysis Failed")
            return

        # Show detailed dialog
        dialog = GCPAnalysisDialog(analysis, self)
        dialog.exec()

    def accept(self):
        """Handle dialog acceptance."""
        # Check minimum training points
        training_points = [cp for cp in self.project.control_points if not cp.is_validation]
        min_required = 4 if self.project.transform_method == 'homography' else 3

        if len(training_points) < min_required:
            if not ask_yes_no(
                self,
                f"You have {len(training_points)} training points but {self.project.transform_method} "
                f"requires at least {min_required}.\n\n"
                "Change some validation points to training, or add more points.\n\n"
                "Do you want to close anyway?",
                "Insufficient Training Points"
            ):
                return

        super().accept()


class GCPAnalysisDialog(BaseDialog):
    """Dialog showing detailed GCP quality analysis results."""

    def __init__(self, analysis, parent=None):
        super().__init__("GCP Quality Analysis", parent, min_width=700, min_height=600)
        self.analysis = analysis
        self.setup_ui()

    def setup_ui(self):
        """Setup the dialog UI."""

        # Summary section
        summary_group = QGroupBox("Summary")
        summary_layout = QFormLayout()

        summary_layout.addRow("Training Points:", QLabel(str(len(self.analysis.point_analyses))))
        summary_layout.addRow("RMSE:", QLabel(f"{self.analysis.rmse_meters:.3f} m"))
        summary_layout.addRow("Mean Error:", QLabel(f"{self.analysis.mean_error_meters:.3f} m"))
        summary_layout.addRow("Std Dev:", QLabel(f"{self.analysis.std_error_meters:.3f} m"))

        if self.analysis.outlier_count > 0:
            outlier_label = QLabel(f"{self.analysis.outlier_count} ({', '.join(self.analysis.outlier_names)})")
            outlier_label.setStyleSheet("color: orange; font-weight: bold;")
            summary_layout.addRow("Outliers:", outlier_label)
        else:
            summary_layout.addRow("Outliers:", QLabel("None"))

        summary_group.setLayout(summary_layout)
        self.get_main_layout().addWidget(summary_group)

        # Spatial patterns section
        patterns_group = QGroupBox("Spatial Error Patterns")
        patterns_layout = QFormLayout()

        x_label = QLabel(f"{self.analysis.x_correlation:.3f}")
        if self.analysis.has_x_pattern:
            direction = "right" if self.analysis.x_correlation > 0 else "left"
            x_label.setText(f"{self.analysis.x_correlation:.3f} (errors increase toward {direction})")
            x_label.setStyleSheet("color: orange;")
        patterns_layout.addRow("X Correlation:", x_label)

        y_label = QLabel(f"{self.analysis.y_correlation:.3f}")
        if self.analysis.has_y_pattern:
            direction = "bottom" if self.analysis.y_correlation > 0 else "top"
            y_label.setText(f"{self.analysis.y_correlation:.3f} (errors increase toward {direction})")
            y_label.setStyleSheet("color: orange;")
        patterns_layout.addRow("Y Correlation:", y_label)

        radial_label = QLabel(f"{self.analysis.radial_correlation:.3f}")
        if self.analysis.has_radial_pattern:
            radial_label.setText(f"{self.analysis.radial_correlation:.3f} (errors increase at edges)")
            radial_label.setStyleSheet("color: orange;")
        patterns_layout.addRow("Radial Correlation:", radial_label)

        patterns_group.setLayout(patterns_layout)
        self.get_main_layout().addWidget(patterns_group)

        # Per-point table
        points_group = QGroupBox("Per-Point Analysis (sorted by error)")
        points_layout = QVBoxLayout()

        self.points_table = QTableWidget()
        self.points_table.setColumnCount(6)
        self.points_table.setHorizontalHeaderLabels([
            "Name", "Error (m)", "Error (px)", "Z-score", "LOO Improvement", "Status"
        ])
        self.points_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.points_table.setRowCount(len(self.analysis.point_analyses))

        for i, p in enumerate(self.analysis.point_analyses):
            self.points_table.setItem(i, 0, QTableWidgetItem(p.name))
            self.points_table.setItem(i, 1, QTableWidgetItem(f"{p.error_meters:.3f}"))
            self.points_table.setItem(i, 2, QTableWidgetItem(f"{p.error_pixels:.2f}"))
            self.points_table.setItem(i, 3, QTableWidgetItem(f"{p.z_score:.2f}"))

            # LOO improvement with color
            loo_item = QTableWidgetItem(f"{p.leave_one_out_improvement:.3f}")
            if p.leave_one_out_improvement > self.analysis.rmse_meters * 0.2:
                loo_item.setForeground(Qt.GlobalColor.red)
            self.points_table.setItem(i, 4, loo_item)

            # Status
            if p.is_outlier:
                status_item = QTableWidgetItem("OUTLIER")
                status_item.setForeground(Qt.GlobalColor.red)
            elif p.leave_one_out_improvement > self.analysis.rmse_meters * 0.3:
                status_item = QTableWidgetItem("Check GPS")
                status_item.setForeground(Qt.GlobalColor.darkYellow)
            else:
                status_item = QTableWidgetItem("OK")
                status_item.setForeground(Qt.GlobalColor.darkGreen)
            self.points_table.setItem(i, 5, status_item)

        points_layout.addWidget(self.points_table)

        # Legend
        legend = QLabel(
            "<small>Z-score: >2.0 = outlier | "
            "LOO Improvement: RMSE reduction if point removed | "
            "Status: Check points marked OUTLIER or 'Check GPS'</small>"
        )
        legend.setWordWrap(True)
        points_layout.addWidget(legend)

        points_group.setLayout(points_layout)
        self.get_main_layout().addWidget(points_group)

        # Recommendations section
        if self.analysis.recommendations:
            rec_group = QGroupBox("Recommendations")
            rec_layout = QVBoxLayout()

            rec_text = QTextEdit()
            rec_text.setReadOnly(True)
            rec_text.setMaximumHeight(120)
            rec_text.setPlainText("\n".join(f"• {r}" for r in self.analysis.recommendations))
            rec_layout.addWidget(rec_text)

            rec_group.setLayout(rec_layout)
            self.get_main_layout().addWidget(rec_group)

        # Close button
        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        button_box.rejected.connect(self.reject)
        self.get_main_layout().addWidget(button_box)
