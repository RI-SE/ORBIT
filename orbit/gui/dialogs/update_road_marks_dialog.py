"""
Dialog for updating the road marks of existing roads from the project's country profile.
"""

from typing import Callable

from PyQt6.QtWidgets import QButtonGroup, QLabel, QRadioButton

from orbit_core.models.country_profile import CountryProfile
from orbit_core.road_marks_update import MarkUpdateResult

from .base_dialog import BaseDialog

#: Computes what an update would change: (selected_only, rebuild) -> result.
PreviewFn = Callable[[bool, bool], MarkUpdateResult]


class UpdateRoadMarksDialog(BaseDialog):
    """Choose scope and mode; shows a live summary of what would change."""

    def __init__(self, profile: CountryProfile, selected_count: int, preview: PreviewFn, parent=None):
        super().__init__("Update Road Markings", parent, min_width=460)
        self._preview = preview
        self._setup_ui(profile, selected_count)
        self._update_summary()

    def _setup_ui(self, profile: CountryProfile, selected_count: int) -> None:
        source = f" ({profile.source})" if profile.source else ""
        info = QLabel(f"Country profile: <b>{profile.name or profile.profile_id}</b>{source}<br>"
                      "Change the country code in Preferences to use another profile.")
        info.setWordWrap(True)
        self._main_layout.addWidget(info)

        scope = self.add_form_group("Roads")
        self.all_radio = QRadioButton("All roads")
        self.selected_radio = QRadioButton(f"Roads selected in the road tree ({selected_count})")
        self.selected_radio.setEnabled(selected_count > 0)
        (self.selected_radio if selected_count else self.all_radio).setChecked(True)
        self._group(scope, self.all_radio, self.selected_radio)

        mode = self.add_form_group("Mode")
        self.fill_radio = QRadioButton("Fill missing dash lengths (keeps line types and widths)")
        self.rebuild_radio = QRadioButton("Rebuild markings from OSM tags and road data")
        self.rebuild_radio.setToolTip(
            "Re-derives centre, lane and edge lines like the OSM import. Roads without OSM tags "
            "use their road type and speed. Lanes with several marks and lanes outside the "
            "carriageway are kept; connecting roads are only filled.")
        self.fill_radio.setChecked(True)
        self._group(mode, self.fill_radio, self.rebuild_radio)

        self.summary_label = QLabel()
        self._main_layout.addWidget(self.summary_label)
        self.create_button_box()

    def _group(self, form, *radios: QRadioButton) -> None:
        group = QButtonGroup(self)
        for radio in radios:
            group.addButton(radio)
            form.addRow(radio)
            radio.toggled.connect(self._update_summary)

    def selected_only(self) -> bool:
        """True to update only the selected roads."""
        return self.selected_radio.isChecked()

    def rebuild(self) -> bool:
        """True for rebuild mode, False for fill mode."""
        return self.rebuild_radio.isChecked()

    def _update_summary(self) -> None:
        """Dry-run the update and show what it would change."""
        result = self._preview(self.selected_only(), self.rebuild())
        text = f"Would change {result.marks} lane marking(s) on {result.roads} road(s)."
        if result.skipped_lanes:
            text += f" {result.skipped_lanes} lane(s) with several marks will be kept."
        self.summary_label.setText(text)
        ok = self._button_box.button(self._button_box.StandardButton.Ok) if self._button_box else None
        if ok:
            ok.setEnabled(result.marks > 0)
