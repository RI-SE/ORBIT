"""
Base dialog class for ORBIT.

Provides common functionality and structure for property editing dialogs.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

# Scrollable dialogs open at most this fraction of the screen's available height
SCREEN_HEIGHT_FRACTION = 0.9

# Appended to a tab title to flag that the tab holds non-default values
TAB_MARKER = " •"


class InfoIconLabel(QWidget):
    """
    A label with an info icon that shows tooltip on hover.

    Used to replace inline explanatory text with a compact icon
    that shows the help text on hover.
    """

    def __init__(self, title: str, info_text: str, bold: bool = True, parent=None):
        """
        Create a label with an info icon.

        Args:
            title: The visible label text
            info_text: Text to show in tooltip when hovering over info icon
            bold: Whether to make the title bold (default True)
            parent: Parent widget
        """
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Title label
        if bold:
            title_label = QLabel(f"<b>{title}</b>")
        else:
            title_label = QLabel(title)
        layout.addWidget(title_label)

        # Info icon button
        info_btn = QToolButton()
        info_btn.setText("ⓘ")
        info_btn.setToolTip(info_text)
        info_btn.setStyleSheet(
            "QToolButton { border: none; color: #666; font-size: 12px; }"
            "QToolButton:hover { color: #333; }"
        )
        info_btn.setCursor(Qt.CursorShape.WhatsThisCursor)
        layout.addWidget(info_btn)

        layout.addStretch()


class BaseDialog(QDialog):
    """
    Base class for property editing dialogs.

    Provides standard dialog structure with:
    - Main vertical layout
    - Helper method to add form groups (QGroupBox with QFormLayout)
    - Standard OK/Cancel buttons
    - Abstract method for loading properties

    Subclasses should:
    1. Call super().__init__(title, parent) in their __init__
    2. Store their data model
    3. Call setup_ui() to create widgets
    4. Call load_properties() to populate widgets
    5. Override load_properties() to load data into widgets
    6. Override accept() to save data back to model
    """

    def __init__(self, title: str, parent=None, min_width: int = None, min_height: int = None,
                 scrollable: bool = False):
        """
        Initialize base dialog.

        Args:
            title: Window title
            parent: Parent widget
            min_width: Minimum width in pixels (optional)
            min_height: Minimum height in pixels (optional)
            scrollable: Put content in a scroll area so the dialog fits small screens;
                the button box stays outside it
        """
        super().__init__(parent)
        self.setWindowTitle(title)

        if min_width:
            self.setMinimumWidth(min_width)
        if min_height:
            self.setMinimumHeight(min_height)

        # Outer layout holds content (_main_layout) above the button box
        self._outer_layout = QVBoxLayout(self)
        self._main_layout = QVBoxLayout()
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._scroll = None
        self._scroll_sized = False
        if scrollable:
            content = QWidget()
            content.setLayout(self._main_layout)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(content)
            self._outer_layout.addWidget(scroll)
            self._scroll = scroll
        else:
            self._outer_layout.addLayout(self._main_layout)

        # Where add_form_group()/get_main_layout() put content: the current tab, or _main_layout
        self._content_layout = self._main_layout
        self._tabs = None

        # Button box will be added at the end
        self._button_box = None

    def showEvent(self, event):
        """Size a scrollable dialog to its content, limited by the screen height."""
        if self._scroll is not None and not self._scroll_sized:
            self._fit_scroll_to_content()
            self._scroll_sized = True
        super().showEvent(event)

    def _fit_scroll_to_content(self):
        """Avoid horizontal scrolling; open tall enough for all content, capped by parent window and screen."""
        content = self._scroll.widget()
        scrollbar_width = self._scroll.verticalScrollBar().sizeHint().width()
        self._scroll.setMinimumWidth(content.minimumSizeHint().width() + scrollbar_width)
        self.layout().activate()  # apply the new minimum before reading/resizing; otherwise the width is stale
        width = max(self.width(), self.minimumSizeHint().width())

        chrome_height = self.sizeHint().height() - self._scroll.sizeHint().height()
        wanted_height = content.sizeHint().height() + chrome_height
        screen = self.screen() or QApplication.primaryScreen()
        max_height = int(screen.availableGeometry().height() * SCREEN_HEIGHT_FRACTION)
        if self.parentWidget() is not None:
            max_height = min(max_height, self.parentWidget().window().height())
        self.resize(width, max(self.minimumHeight(), min(wanted_height, max_height)))

    def add_form_group(self, title: str) -> QFormLayout:
        """
        Add a QGroupBox with QFormLayout and return the form layout.

        This is a convenience method for creating standard form sections.
        The group box is added to the content layout, which is always above
        the button box.

        Args:
            title: Title for the group box

        Returns:
            QFormLayout that can be used to add form rows

        Example:
            layout = self.add_form_group("Basic Properties")
            layout.addRow("Name:", self.name_edit)
            layout.addRow("Type:", self.type_combo)
        """
        group = QGroupBox(title)
        form_layout = QFormLayout()
        form_layout.setVerticalSpacing(4)  # Tighter row spacing
        group.setLayout(form_layout)

        self._content_layout.addWidget(group)

        return form_layout

    def add_form_group_with_info(self, title: str, info_text: str) -> QFormLayout:
        """
        Add a QGroupBox with title + info icon tooltip.

        Similar to add_form_group() but includes an info icon next to the title
        that shows explanatory text on hover.

        Args:
            title: Title for the group box
            info_text: Text to show in tooltip when hovering over info icon

        Returns:
            QFormLayout that can be used to add form rows
        """
        group = QGroupBox()
        group_layout = QVBoxLayout()
        group_layout.setContentsMargins(10, 10, 10, 10)
        group_layout.setSpacing(6)

        # Title with info icon
        title_widget = InfoIconLabel(title, info_text)
        group_layout.addWidget(title_widget)

        # Form layout for content
        form_layout = QFormLayout()
        form_layout.setVerticalSpacing(4)
        group_layout.addLayout(form_layout)

        group.setLayout(group_layout)

        self._content_layout.addWidget(group)

        return form_layout

    def create_button_box(self, buttons=None):
        """
        Create standard OK/Cancel button box.

        Should be called at the end of setup_ui() in subclasses.
        Creates a QDialogButtonBox with OK and Cancel buttons and
        connects them to accept() and reject().

        Args:
            buttons: Optional StandardButton flags. Defaults to Ok | Cancel
        """
        if buttons is None:
            buttons = (
                QDialogButtonBox.StandardButton.Ok |
                QDialogButtonBox.StandardButton.Cancel
            )

        self.end_tabs()
        self._button_box = QDialogButtonBox(buttons)
        self._button_box.accepted.connect(self.accept)
        self._button_box.rejected.connect(self.reject)
        self._outer_layout.addWidget(self._button_box)

    def get_main_layout(self) -> QVBoxLayout:
        """
        Get the layout for adding custom widgets: the current tab's layout, or the main layout.

        Use this when you need to add widgets that aren't form groups,
        such as lists, tables, or custom layouts.
        """
        return self._content_layout

    def add_tab(self, title: str) -> QVBoxLayout:
        """
        Start a new tab; later content goes into it until the next add_tab() or end_tabs().

        Tabs split a dialog into separate topics. Use CollapsibleSection for
        rarely used details within a topic.
        """
        if self._tabs is None:
            self._tabs = QTabWidget()
            self._main_layout.addWidget(self._tabs)
        else:
            self._content_layout.addStretch()
        page = QWidget()
        self._content_layout = QVBoxLayout(page)
        self._tabs.addTab(page, title)
        return self._content_layout

    def mark_tab(self, title: str, marked: bool = True):
        """Flag (or unflag) the tab with this title as holding non-default values."""
        if self._tabs is None:
            return
        for i in range(self._tabs.count()):
            if self._tabs.tabText(i).removesuffix(TAB_MARKER) == title:
                self._tabs.setTabText(i, title + TAB_MARKER if marked else title)
                self._tabs.setTabToolTip(i, "Contains non-default values" if marked else "")

    def end_tabs(self):
        """Finish the tab widget; later content goes below it. Called by create_button_box()."""
        if self._content_layout is not self._main_layout:
            self._content_layout.addStretch()
            self._content_layout = self._main_layout

    def reveal_widget(self, widget: QWidget):
        """Switch to the tab and expand the foldouts containing widget, e.g. to show a validation error."""
        from ..widgets.collapsible_section import CollapsibleSection  # lazy: widgets import dialogs

        parent = widget.parentWidget()
        while parent is not None and parent is not self:
            if isinstance(parent, CollapsibleSection):
                parent.set_expanded(True)
            parent = parent.parentWidget()
        if self._tabs is not None:
            for i in range(self._tabs.count()):
                if self._tabs.widget(i).isAncestorOf(widget):
                    self._tabs.setCurrentIndex(i)
                    break
        widget.setFocus()

    def load_properties(self):
        """
        Load data into form widgets.

        Subclasses must implement this method to populate widgets
        from their data model.

        Example:
            def load_properties(self):
                self.name_edit.setText(self.road.name)
                self.speed_spin.setValue(self.road.speed_limit)
        """
        raise NotImplementedError("Subclasses must implement load_properties()")

    def setup_ui(self):
        """
        Setup the dialog UI.

        Subclasses must implement this method to create all widgets
        and layouts. Should call create_button_box() at the end.

        Example:
            def setup_ui(self):
                # Create widgets
                self.name_edit = QLineEdit()

                # Add form groups
                layout = self.add_form_group("Basic Properties")
                layout.addRow("Name:", self.name_edit)

                # Create buttons
                self.create_button_box()
        """
        raise NotImplementedError("Subclasses must implement setup_ui()")

    @classmethod
    def show_and_accept(cls, *args, parent=None, **kwargs) -> bool:
        """
        Convenience method to show dialog and return True if accepted.

        This is a template method that subclasses can use in their static
        edit methods for a consistent pattern.

        Args:
            *args: Positional arguments for dialog constructor
            parent: Parent widget (passed as keyword argument)
            **kwargs: Additional keyword arguments for dialog constructor

        Returns:
            True if user clicked OK/Accept, False if cancelled

        Example:
            @classmethod
            def edit_lane(cls, lane, project=None, parent=None):
                '''Show dialog to edit lane properties.'''
                return cls.show_and_accept(lane, project, parent=parent)
        """
        dialog = cls(*args, parent=parent, **kwargs)
        return dialog.exec() == QDialog.DialogCode.Accepted

    # Note: accept() should be overridden in subclasses to save data
    # def accept(self):
    #     # Save data to model
    #     self.model.name = self.name_edit.text()
    #     super().accept()
