"""Tests for orbit_core.importers.opendrive_importer module."""

from unittest.mock import Mock

import pytest

from orbit_core.importers import opendrive_importer
from orbit_core.importers.opendrive_importer import ImportMode, ImportOptions, ImportResult, OpenDriveImporter
from orbit_core.importers.opendrive_parser import LaneRoadMark
from orbit_core.models import Polyline, Project, Road
from orbit_core.models.lane import LaneType as ORBITLaneType
from orbit_core.models.polyline import LineType, RoadMarkType
from orbit_core.models.road import RoadType

# Import classes


class TestImportMode:
    """Tests for ImportMode enum."""

    def test_add_mode(self):
        """ADD mode has value 'add'."""
        assert ImportMode.ADD.value == "add"

    def test_replace_mode(self):
        """REPLACE mode has value 'replace'."""
        assert ImportMode.REPLACE.value == "replace"


class TestImportOptions:
    """Tests for ImportOptions dataclass."""

    def test_default_values(self):
        """Default values are set correctly."""
        options = ImportOptions()

        assert options.import_mode == ImportMode.ADD
        assert options.scale_pixels_per_meter == 10.0
        assert options.auto_create_control_points is False
        assert options.verbose is False

    def test_custom_values(self):
        """Custom values can be set."""
        options = ImportOptions(
            import_mode=ImportMode.REPLACE,
            scale_pixels_per_meter=5.0,
            auto_create_control_points=True,
            verbose=True
        )

        assert options.import_mode == ImportMode.REPLACE
        assert options.scale_pixels_per_meter == 5.0
        assert options.auto_create_control_points is True
        assert options.verbose is True


class TestImportResult:
    """Tests for ImportResult dataclass."""

    def test_default_values(self):
        """Default values are set correctly."""
        result = ImportResult()

        assert result.success is False
        assert result.error_message is None
        assert result.roads_imported == 0
        assert result.connecting_roads_imported == 0
        assert result.junctions_imported == 0
        assert result.signals_imported == 0
        assert result.objects_imported == 0
        assert result.parking_imported == 0
        assert result.polylines_imported == 0
        assert result.control_points_created == 0
        assert result.roads_skipped_duplicate == 0
        assert result.geometry_conversions == []
        assert result.features_skipped == {}
        assert result.elevation_profiles_imported == 0
        assert result.warnings == []
        assert result.transform_mode is None
        assert result.scale_used is None

    def test_success_result(self):
        """Successful import result."""
        result = ImportResult(
            success=True,
            roads_imported=5,
            junctions_imported=2,
            signals_imported=3,
            objects_imported=10,
            parking_imported=4,
            polylines_imported=5
        )

        assert result.success is True
        assert result.roads_imported == 5
        assert result.junctions_imported == 2
        assert result.signals_imported == 3
        assert result.objects_imported == 10
        assert result.parking_imported == 4
        assert result.polylines_imported == 5

    def test_error_result(self):
        """Error result with message."""
        result = ImportResult(
            success=False,
            error_message="File not found"
        )

        assert result.success is False
        assert result.error_message == "File not found"

    def test_with_warnings(self):
        """Result with warnings."""
        result = ImportResult(
            success=True,
            warnings=["Road 1 has no lanes", "Junction 2 has no connections"]
        )

        assert result.success is True
        assert len(result.warnings) == 2


class MockTransformer:
    """Mock coordinate transformer for testing."""

    def __init__(self, scale=(1.0, 1.0)):
        self.scale_x, self.scale_y = scale

    def get_scale_factor(self):
        return (self.scale_x, self.scale_y)

    def pixels_to_meters_batch(self, points):
        return [(p[0] * self.scale_x, p[1] * self.scale_y) for p in points]

    def meters_to_latlon(self, x_m, y_m):
        # Simple mock conversion
        return (y_m / 111000, x_m / 111000)

    def pixel_to_geo(self, px, py):
        return (px / 111000, py / 111000)


class TestOpenDriveImporterInit:
    """Tests for OpenDriveImporter initialization."""

    @pytest.fixture
    def empty_project(self):
        return Project()

    @pytest.fixture
    def mock_transformer(self):
        return MockTransformer()

    def test_init(self, empty_project, mock_transformer):
        """Initialize OpenDriveImporter."""
        importer = OpenDriveImporter(
            project=empty_project,
            orbit_transformer=mock_transformer,
            image_width=1000,
            image_height=800
        )

        assert importer.project is empty_project
        assert importer.orbit_transformer is mock_transformer
        assert importer.image_width == 1000
        assert importer.image_height == 800

    def test_init_sets_tracking(self, empty_project, mock_transformer):
        """OpenDriveImporter initializes tracking dicts and sets."""
        importer = OpenDriveImporter(
            project=empty_project,
            orbit_transformer=mock_transformer,
            image_width=1000,
            image_height=800
        )

        assert importer.odr_road_to_orbit == {}
        assert importer.odr_junction_to_orbit == {}
        assert importer.imported_odr_road_ids == set()
        assert importer.pending_connecting_roads == []


class TestConvertRoadType:
    """Tests for _convert_road_type method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    def test_motorway(self, importer):
        """Convert motorway type."""
        result = importer._convert_road_type('motorway')
        assert result == RoadType.MOTORWAY

    def test_rural(self, importer):
        """Convert rural type."""
        result = importer._convert_road_type('rural')
        assert result == RoadType.RURAL

    def test_town(self, importer):
        """Convert town type."""
        result = importer._convert_road_type('town')
        assert result == RoadType.TOWN

    def test_low_speed(self, importer):
        """Convert lowSpeed type."""
        result = importer._convert_road_type('lowSpeed')
        assert result == RoadType.LOW_SPEED

    def test_pedestrian(self, importer):
        """Convert pedestrian type."""
        result = importer._convert_road_type('pedestrian')
        assert result == RoadType.PEDESTRIAN

    def test_bicycle(self, importer):
        """Convert bicycle type."""
        result = importer._convert_road_type('bicycle')
        assert result == RoadType.BICYCLE

    def test_unknown(self, importer):
        """Unknown type returns UNKNOWN."""
        result = importer._convert_road_type('something_else')
        assert result == RoadType.UNKNOWN


class TestConvertLaneType:
    """Tests for _convert_lane_type method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    def test_driving(self, importer):
        """Convert driving lane type."""
        result = importer._convert_lane_type('driving')
        assert result == ORBITLaneType.DRIVING

    def test_biking(self, importer):
        """Convert biking lane type."""
        result = importer._convert_lane_type('biking')
        assert result == ORBITLaneType.BIKING

    def test_sidewalk(self, importer):
        """Convert sidewalk lane type."""
        result = importer._convert_lane_type('sidewalk')
        assert result == ORBITLaneType.SIDEWALK

    def test_border(self, importer):
        """Convert border lane type."""
        result = importer._convert_lane_type('border')
        assert result == ORBITLaneType.BORDER

    def test_parking(self, importer):
        """Convert parking lane type."""
        result = importer._convert_lane_type('parking')
        assert result == ORBITLaneType.PARKING

    def test_unknown_defaults_driving(self, importer):
        """Unknown type defaults to DRIVING."""
        result = importer._convert_lane_type('unknown_type')
        assert result == ORBITLaneType.DRIVING


class TestConvertRoadMarkType:
    """Tests for _convert_road_mark_type method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    def test_solid(self, importer):
        """Convert solid road mark type."""
        result = importer._convert_road_mark_type('solid')
        assert result == RoadMarkType.SOLID

    def test_broken(self, importer):
        """Convert broken road mark type."""
        result = importer._convert_road_mark_type('broken')
        assert result == RoadMarkType.BROKEN

    def test_solid_solid(self, importer):
        """Convert solid solid road mark type."""
        result = importer._convert_road_mark_type('solid solid')
        assert result == RoadMarkType.SOLID_SOLID

    def test_solid_broken(self, importer):
        """Convert solid broken road mark type."""
        result = importer._convert_road_mark_type('solid broken')
        assert result == RoadMarkType.SOLID_BROKEN

    def test_broken_solid(self, importer):
        """Convert broken solid road mark type."""
        result = importer._convert_road_mark_type('broken solid')
        assert result == RoadMarkType.BROKEN_SOLID

    def test_curb(self, importer):
        """Convert curb road mark type."""
        result = importer._convert_road_mark_type('curb')
        assert result == RoadMarkType.CURB

    def test_grass(self, importer):
        """Convert grass road mark type."""
        result = importer._convert_road_mark_type('grass')
        assert result == RoadMarkType.GRASS

    def test_unknown_defaults_solid(self, importer):
        """Unknown type defaults to SOLID."""
        result = importer._convert_road_mark_type('unknown')
        assert result == RoadMarkType.SOLID


class TestConvertSignalType:
    """Tests for _convert_signal_type method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    @pytest.fixture
    def mock_signal(self):
        """Create mock ODRSignal."""
        signal = Mock()
        signal.type = ""
        signal.value = ""
        signal.country = ""
        signal.dynamic = "no"
        return signal

    def test_swedish_stop_sign(self, importer, mock_signal):
        """Convert Swedish stop sign (code 201)."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "201"
        mock_signal.country = "se"

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.STOP
        assert value is None

    def test_swedish_give_way(self, importer, mock_signal):
        """Convert Swedish give way sign (code 206)."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "206"
        mock_signal.country = "se"

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.GIVE_WAY

    def test_swedish_speed_limit(self, importer, mock_signal):
        """Convert Swedish speed limit sign (code 274)."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "274"
        mock_signal.value = "50"
        mock_signal.country = "se"

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.SPEED_LIMIT
        assert value == 50

    def test_german_stop_sign(self, importer, mock_signal):
        """Convert German stop sign (code 206)."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "206"
        mock_signal.country = "de"

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.STOP

    def test_text_speed_limit(self, importer, mock_signal):
        """Convert text-based speed limit."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "speed_limit"
        mock_signal.value = "70"
        mock_signal.country = ""

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.SPEED_LIMIT
        assert value == 70

    def test_text_stop(self, importer, mock_signal):
        """Convert text-based stop sign."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "stop_sign"

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.STOP

    def test_traffic_signal(self, importer, mock_signal):
        """Convert traffic signal."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "traffic_signal"
        mock_signal.dynamic = "yes"

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.TRAFFIC_SIGNALS

    def test_unsupported_type(self, importer, mock_signal):
        """Unrecognized type falls back to CUSTOM for round-trip preservation."""
        from orbit_core.models.signal import SignalType
        mock_signal.type = "unknown_sign_type"
        mock_signal.country = ""

        signal_type, value = importer._convert_signal_type(mock_signal)

        assert signal_type == SignalType.CUSTOM
        assert value is None


class TestConvertObjectType:
    """Tests for _convert_object_type method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    def test_lamppost(self, importer):
        """Convert lamppost object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('lamp')
        assert result == ObjectType.LAMPPOST

    def test_pole(self, importer):
        """Convert pole object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('pole')
        assert result == ObjectType.LAMPPOST

    def test_guardrail(self, importer):
        """Convert guardrail object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('guardrail')
        assert result == ObjectType.GUARDRAIL

    def test_barrier(self, importer):
        """Convert barrier object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('barrier')
        assert result == ObjectType.GUARDRAIL

    def test_building(self, importer):
        """Convert building object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('building')
        assert result == ObjectType.BUILDING

    def test_tree(self, importer):
        """Convert tree object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('tree')
        assert result == ObjectType.TREE_BROADLEAF

    def test_conifer_tree(self, importer):
        """Convert conifer tree object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('tree_conifer')
        assert result == ObjectType.TREE_CONIFER

    def test_bush(self, importer):
        """Convert bush object type."""
        from orbit_core.models.object import ObjectType
        result = importer._convert_object_type('bush')
        assert result == ObjectType.BUSH

    def test_unsupported(self, importer):
        """Unsupported type returns None."""
        result = importer._convert_object_type('unknown_object')
        assert result is None


class TestShouldSkipRoad:
    """Tests for _should_skip_road method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    @pytest.fixture
    def mock_odr_road(self):
        road = Mock()
        road.id = "road_1"
        return road

    def test_replace_mode_never_skips(self, importer, mock_odr_road):
        """In REPLACE mode, roads are never skipped."""
        options = ImportOptions(import_mode=ImportMode.REPLACE)
        importer.imported_odr_road_ids.add("road_1")

        result = importer._should_skip_road(mock_odr_road, options)

        assert result is False

    def test_add_mode_skips_duplicate(self, importer, mock_odr_road):
        """In ADD mode, duplicate roads are skipped."""
        options = ImportOptions(import_mode=ImportMode.ADD)
        importer.imported_odr_road_ids.add("road_1")

        result = importer._should_skip_road(mock_odr_road, options)

        assert result is True

    def test_add_mode_new_road_not_skipped(self, importer, mock_odr_road):
        """In ADD mode, new roads are not skipped."""
        options = ImportOptions(import_mode=ImportMode.ADD)

        result = importer._should_skip_road(mock_odr_road, options)

        assert result is False


class TestCollectSamplePoints:
    """Tests for _collect_sample_points method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        imp = OpenDriveImporter(project, None, 1000, 800)
        # Mock odr_data
        imp.odr_data = Mock()
        return imp

    def test_collects_from_all_roads(self, importer):
        """Collects points from all roads."""
        # Mock roads with geometry
        road1 = Mock()
        road1.geometry = [Mock(x=0, y=0), Mock(x=100, y=100)]

        road2 = Mock()
        road2.geometry = [Mock(x=200, y=200)]

        importer.odr_data.roads = [road1, road2]

        points = importer._collect_sample_points()

        assert len(points) == 3
        assert (0, 0) in points
        assert (100, 100) in points
        assert (200, 200) in points

    def test_empty_roads(self, importer):
        """Returns empty list for empty roads."""
        importer.odr_data.roads = []

        points = importer._collect_sample_points()

        assert points == []


class TestFindAllSharedPoints:
    """Tests for _find_all_shared_points method."""

    @pytest.fixture
    def project(self):
        return Project()

    @pytest.fixture
    def importer(self, project):
        return OpenDriveImporter(project, None, 1000, 800)

    def test_find_shared_endpoint(self, importer):
        """Find shared point at road endpoints."""
        # Create two roads with touching endpoints
        centerline1 = Polyline(id="1")
        centerline1.line_type = LineType.CENTERLINE
        centerline1.points = [(0, 0), (100, 100)]
        importer.project.polylines.append(centerline1)

        road1 = Road(id="1")
        road1.centerline_id = centerline1.id
        importer.project.roads.append(road1)

        centerline2 = Polyline(id="2")
        centerline2.line_type = LineType.CENTERLINE
        centerline2.points = [(100, 100), (200, 0)]  # Starts where road1 ends
        importer.project.polylines.append(centerline2)

        road2 = Road(id="2")
        road2.centerline_id = centerline2.id
        importer.project.roads.append(road2)

        shared = importer._find_all_shared_points(road1.id, road2.id, tolerance=10.0)

        assert len(shared) == 1
        assert shared[0] == (100, 100)

    def test_no_shared_points(self, importer):
        """No shared points between distant roads."""
        centerline1 = Polyline(id="1")
        centerline1.line_type = LineType.CENTERLINE
        centerline1.points = [(0, 0), (100, 0)]
        importer.project.polylines.append(centerline1)

        road1 = Road(id="1")
        road1.centerline_id = centerline1.id
        importer.project.roads.append(road1)

        centerline2 = Polyline(id="2")
        centerline2.line_type = LineType.CENTERLINE
        centerline2.points = [(500, 500), (600, 500)]  # Far away
        importer.project.polylines.append(centerline2)

        road2 = Road(id="2")
        road2.centerline_id = centerline2.id
        importer.project.roads.append(road2)

        shared = importer._find_all_shared_points(road1.id, road2.id, tolerance=10.0)

        assert shared == []

    def test_missing_road_returns_empty(self, importer):
        """Returns empty list if road doesn't exist."""
        shared = importer._find_all_shared_points("nonexistent1", "nonexistent2")

        assert shared == []


class TestCalculatePositionFromST:
    """Tests for _calculate_position_from_st method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        imp = OpenDriveImporter(project, None, 1000, 800)
        imp.coord_transform = Mock()
        imp.coord_transform.metric_to_pixel = Mock(return_value=(500.0, 500.0))
        return imp

    def test_calculate_position_simple(self, importer):
        """Calculate position for simple straight road."""
        mock_road = Mock()
        mock_geom = Mock()
        mock_geom.s = 0
        mock_geom.length = 100
        mock_geom.x = 0
        mock_geom.y = 0
        mock_geom.hdg = 0  # Heading east
        mock_road.geometry = [mock_geom]

        result = importer._calculate_position_from_st(50.0, 0.0, mock_road)

        assert result == (500.0, 500.0)

    def test_calculate_position_with_offset(self, importer):
        """Calculate position with lateral offset."""
        mock_road = Mock()
        mock_geom = Mock()
        mock_geom.s = 0
        mock_geom.length = 100
        mock_geom.x = 0
        mock_geom.y = 0
        mock_geom.hdg = 0  # Heading east
        mock_road.geometry = [mock_geom]

        # s=50, t=5 (5m to the left)
        _result = importer._calculate_position_from_st(50.0, 5.0, mock_road)

        # Should be called with offset applied
        assert importer.coord_transform.metric_to_pixel.called

    def test_calculate_position_no_geometry(self, importer):
        """Returns None if no geometry."""
        mock_road = Mock()
        mock_road.geometry = []

        result = importer._calculate_position_from_st(50.0, 0.0, mock_road)

        assert result is None


class TestImportResultAdditional:
    """Additional tests for ImportResult."""

    def test_total_imported(self):
        """Calculate total imported items."""
        result = ImportResult(
            success=True,
            roads_imported=10,
            junctions_imported=5,
            signals_imported=3,
            objects_imported=7,
            parking_imported=2
        )

        total = (result.roads_imported +
                 result.junctions_imported +
                 result.signals_imported +
                 result.objects_imported +
                 result.parking_imported)

        assert total == 27

    def test_result_with_transform_info(self):
        """Result with transform information."""
        result = ImportResult(
            success=True,
            transform_mode="georeferenced",
            scale_used=0.5
        )

        assert result.transform_mode == "georeferenced"
        assert result.scale_used == 0.5


class TestConvertLane:
    """Tests for _convert_lane method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    @pytest.fixture
    def mock_odr_lane(self):
        lane = Mock()
        lane.id = -1
        lane.type = "driving"
        lane.widths = []
        lane.road_marks = []
        lane.speed_limits = []
        lane.materials = []
        lane.heights = []
        lane.link = None
        lane.direction = "forward"
        lane.advisory = None
        lane.level = False
        return lane

    def test_convert_lane_basic(self, importer, mock_odr_lane):
        """Convert basic lane."""
        result = importer._convert_lane(mock_odr_lane, 'right')

        assert result.id == -1
        assert result.lane_type == ORBITLaneType.DRIVING
        assert result.width == 3.5  # Default

    def test_convert_lane_with_width(self, importer, mock_odr_lane):
        """Convert lane with width polynomial."""
        width = Mock()
        width.a = 4.0
        width.b = 0.01
        width.c = 0.0
        width.d = 0.0
        mock_odr_lane.widths = [width]

        result = importer._convert_lane(mock_odr_lane, 'right')

        assert result.width == 4.0
        assert result.width_b == 0.01

    def test_convert_lane_with_road_mark(self, importer, mock_odr_lane):
        """Convert lane with road mark."""
        mock_odr_lane.road_marks = [LaneRoadMark(0.0, "broken", color="yellow", width=0.15)]

        result = importer._convert_lane(mock_odr_lane, 'right')

        assert result.road_mark_type == RoadMarkType.BROKEN
        assert result.road_mark_color == "yellow"
        assert result.road_mark_width == 0.15

    def test_convert_lane_with_speed_limit(self, importer, mock_odr_lane):
        """Convert lane with speed limit."""
        speed = Mock()
        speed.max_speed = 50.0
        speed.unit = "km/h"
        mock_odr_lane.speed_limits = [speed]

        result = importer._convert_lane(mock_odr_lane, 'right')

        assert result.speed_limit == 50.0
        assert result.speed_limit_unit == "km/h"

    def test_convert_lane_with_link(self, importer, mock_odr_lane):
        """Convert lane with predecessor/successor links."""
        link = Mock()
        link.predecessor_id = 1
        link.successor_id = 2
        mock_odr_lane.link = link

        result = importer._convert_lane(mock_odr_lane, 'right')

        assert result.predecessor_id == 1
        assert result.successor_id == 2


class TestImportLaneSections:
    """Tests for _import_lane_sections method."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    def test_import_single_section(self, importer):
        """Import single lane section."""
        mock_section = Mock()
        mock_section.s = 0.0
        mock_section.single_side = None
        mock_section.left_lanes = []
        mock_section.right_lanes = []
        mock_section.center_lanes = []

        centerline_points = [(0, 0), (100, 0), (200, 0)]
        road_length = 200.0

        sections = importer._import_lane_sections(
            [mock_section], road_length, centerline_points
        )

        assert len(sections) == 1
        assert sections[0].section_number == 1

    def test_import_multiple_sections(self, importer):
        """Import multiple lane sections."""
        mock_section1 = Mock()
        mock_section1.s = 0.0
        mock_section1.single_side = None
        mock_section1.left_lanes = []
        mock_section1.right_lanes = []
        mock_section1.center_lanes = []

        mock_section2 = Mock()
        mock_section2.s = 100.0
        mock_section2.single_side = None
        mock_section2.left_lanes = []
        mock_section2.right_lanes = []
        mock_section2.center_lanes = []

        centerline_points = [(0, 0), (100, 0), (200, 0)]
        road_length = 200.0

        sections = importer._import_lane_sections(
            [mock_section1, mock_section2], road_length, centerline_points
        )

        assert len(sections) == 2
        assert sections[0].section_number == 1
        assert sections[1].section_number == 2

    def test_import_section_with_lanes(self, importer):
        """Import section with left and right lanes."""
        left_lane = Mock()
        left_lane.id = 1
        left_lane.type = "driving"
        left_lane.widths = []
        left_lane.road_marks = []
        left_lane.speed_limits = []
        left_lane.materials = []
        left_lane.heights = []
        left_lane.link = None
        left_lane.direction = "forward"
        left_lane.advisory = None
        left_lane.level = False

        right_lane = Mock()
        right_lane.id = -1
        right_lane.type = "driving"
        right_lane.widths = []
        right_lane.road_marks = []
        right_lane.speed_limits = []
        right_lane.materials = []
        right_lane.heights = []
        right_lane.link = None
        right_lane.direction = "forward"
        right_lane.advisory = None
        right_lane.level = False

        mock_section = Mock()
        mock_section.s = 0.0
        mock_section.single_side = None
        mock_section.left_lanes = [left_lane]
        mock_section.right_lanes = [right_lane]
        mock_section.center_lanes = []

        centerline_points = [(0, 0), (100, 0)]
        road_length = 100.0

        sections = importer._import_lane_sections(
            [mock_section], road_length, centerline_points
        )

        assert len(sections) == 1
        assert len(sections[0].lanes) == 2  # left + right (no center)

    def test_center_lane_road_mark_imported(self, importer):
        """Center lane is kept with zero width so its road mark survives round-trip."""
        center = self._tapering_lane(0)
        center.widths = []
        center.type = "none"
        center.road_marks = [LaneRoadMark(0.0, "broken", color="yellow")]
        mock_section = Mock()
        mock_section.s = 0.0
        mock_section.single_side = None
        mock_section.left_lanes = []
        mock_section.right_lanes = [self._tapering_lane(-1)]
        mock_section.center_lanes = [center]

        sections = importer._import_lane_sections([mock_section], 100.0, [(0, 0), (100, 0)])

        center_lane = sections[0].get_lane(0)
        assert center_lane is not None
        assert center_lane.width == 0.0
        assert center_lane.road_mark_type == RoadMarkType.BROKEN
        assert center_lane.road_mark_color == "yellow"

    def test_center_only_section_gets_default_lanes(self, importer):
        """A section with only a center lane still gets default driving lanes."""
        center = self._tapering_lane(0)
        center.widths = []
        mock_section = Mock()
        mock_section.s = 0.0
        mock_section.single_side = None
        mock_section.left_lanes = []
        mock_section.right_lanes = []
        mock_section.center_lanes = [center]

        sections = importer._import_lane_sections([mock_section], 100.0, [(0, 0), (100, 0)])

        assert sorted(lane.id for lane in sections[0].lanes) == [-1, 0, 1]

    def test_all_road_marks_imported(self, importer):
        """Every roadMark becomes a RoadMark; a gap before the first is filled with 'none'."""
        lane = self._tapering_lane(-1)
        lane.road_marks = [LaneRoadMark(40.0, "solid", lane_change="none", line_length=None),
                           LaneRoadMark(20.0, "broken", line_length=3.0, line_space=9.0)]

        result = importer._convert_lane(lane, 'right')

        assert [(m.s_offset, m.mark_type) for m in result.road_marks] == [
            (0.0, RoadMarkType.NONE), (20.0, RoadMarkType.BROKEN), (40.0, RoadMarkType.SOLID)]
        assert (result.road_marks[1].line_length, result.road_marks[1].line_space) == (3.0, 9.0)
        assert result.road_marks[2].lane_change == "none"

    @staticmethod
    def _tapering_lane(lane_id):
        width = Mock()
        width.a, width.b, width.c, width.d = 3.0, 0.01, 0.0, 0.0
        lane = Mock()
        lane.id = lane_id
        lane.type = "driving"
        lane.widths = [width]
        lane.road_marks = []
        lane.speed_limits = []
        lane.materials = []
        lane.heights = []
        lane.link = None
        lane.direction = "forward"
        lane.advisory = None
        lane.level = False
        return lane

    def test_single_section_linear_taper_sets_width_end(self, importer):
        """A linear width polynomial becomes an editable width_end on a single-section road."""
        mock_section = Mock()
        mock_section.s = 0.0
        mock_section.single_side = None
        mock_section.left_lanes = []
        mock_section.right_lanes = [self._tapering_lane(-1)]
        mock_section.center_lanes = []

        sections = importer._import_lane_sections(
            [mock_section], 100.0, [(0, 0), (100, 0)]
        )

        lane = sections[0].lanes[0]
        # width_end = a + b*length = 3.0 + 0.01*100 = 4.0; polynomial cleared.
        assert lane.width == pytest.approx(3.0)
        assert lane.width_end == pytest.approx(4.0)
        assert lane.width_b == 0.0
        assert lane.has_variable_width

    def test_multi_section_keeps_polynomial(self, importer):
        """Multi-section roads keep the polynomial (render length differs from section)."""
        s1 = Mock()
        s1.s = 0.0
        s1.single_side = None
        s1.left_lanes = []
        s1.right_lanes = [self._tapering_lane(-1)]
        s1.center_lanes = []
        s2 = Mock()
        s2.s = 50.0
        s2.single_side = None
        s2.left_lanes = []
        s2.right_lanes = [self._tapering_lane(-1)]
        s2.center_lanes = []

        sections = importer._import_lane_sections(
            [s1, s2], 100.0, [(0, 0), (50, 0), (100, 0)]
        )

        lane = sections[0].lanes[0]
        assert lane.width_b == pytest.approx(0.01)
        assert lane.width_end is None


class TestImportResultWarnings:
    """Tests for ImportResult warnings handling."""

    def test_warnings_list_empty_by_default(self):
        """Warnings list is empty by default."""
        result = ImportResult()
        assert result.warnings == []

    def test_warnings_can_be_appended(self):
        """Warnings can be appended to list."""
        result = ImportResult()
        result.warnings.append("Road 1 has no lanes")
        result.warnings.append("Junction 2 has no connections")

        assert len(result.warnings) == 2

    def test_features_skipped_empty_by_default(self):
        """Features skipped dict is empty by default."""
        result = ImportResult()
        assert result.features_skipped == {}

    def test_features_skipped_can_track_counts(self):
        """Features skipped dict can track counts."""
        result = ImportResult()
        result.features_skipped['lateralProfile'] = 5
        result.features_skipped['signals'] = 3

        assert result.features_skipped['lateralProfile'] == 5
        assert result.features_skipped['signals'] == 3


class TestImportFromFile:
    """Tests for import_from_file method."""

    @pytest.fixture
    def mock_transformer(self):
        transformer = Mock()
        transformer.pixels_to_meters_batch = Mock(return_value=[(0, 0)])
        transformer.meters_to_latlon = Mock(return_value=(57.7, 12.9))
        return transformer

    @pytest.fixture
    def empty_project(self):
        return Project()

    def test_import_nonexistent_file(self, empty_project, mock_transformer):
        """Import from nonexistent file returns error."""
        importer = OpenDriveImporter(
            project=empty_project,
            orbit_transformer=mock_transformer,
            image_width=1000,
            image_height=800
        )

        result = importer.import_from_file("/nonexistent/file.xodr")

        assert result.success is False
        assert "parse" in result.error_message.lower() or "failed" in result.error_message.lower()

    def test_import_clears_state(self, empty_project, mock_transformer):
        """Import clears previous import state."""
        importer = OpenDriveImporter(
            project=empty_project,
            orbit_transformer=mock_transformer,
            image_width=1000,
            image_height=800
        )

        # Add some state
        importer.odr_road_to_orbit["old_road"] = "old_orbit_id"
        importer.imported_odr_road_ids.add("old_road")

        # Import (will fail but should clear state first)
        _result = importer.import_from_file("/nonexistent/file.xodr")

        # State should be cleared
        assert "old_road" not in importer.odr_road_to_orbit
        assert "old_road" not in importer.imported_odr_road_ids


class TestConvertLaneMaterials:
    """Tests for lane material conversion."""

    @pytest.fixture
    def importer(self):
        project = Project()
        return OpenDriveImporter(project, None, 1000, 800)

    @pytest.fixture
    def mock_odr_lane(self):
        lane = Mock()
        lane.id = -1
        lane.type = "driving"
        lane.widths = []
        lane.road_marks = []
        lane.speed_limits = []
        lane.heights = []
        lane.link = None
        lane.direction = "forward"
        lane.advisory = None
        lane.level = False
        return lane

    def test_convert_lane_with_materials(self, importer, mock_odr_lane):
        """Convert lane with material properties."""
        material = Mock()
        material.s_offset = 0.0
        material.friction = 0.8
        material.roughness = 0.01
        material.surface = "asphalt"
        mock_odr_lane.materials = [material]

        result = importer._convert_lane(mock_odr_lane, 'right')

        assert len(result.materials) == 1
        assert result.materials[0] == (0.0, 0.8, 0.01, "asphalt")

    def test_convert_lane_with_heights(self, importer, mock_odr_lane):
        """Convert lane with height offsets."""
        height = Mock()
        height.s_offset = 0.0
        height.inner = 0.1
        height.outer = 0.2
        mock_odr_lane.heights = [height]
        mock_odr_lane.materials = []

        result = importer._convert_lane(mock_odr_lane, 'right')

        assert len(result.heights) == 1
        assert result.heights[0] == (0.0, 0.1, 0.2)


class TestImportOptionsDefault:
    """Tests for import options defaults."""

    def test_default_import_mode_is_add(self):
        """Default import mode is ADD."""
        options = opendrive_importer.ImportOptions()
        assert options.import_mode == opendrive_importer.ImportMode.ADD

    def test_default_scale(self):
        """Default scale is 10.0 pixels per meter."""
        options = opendrive_importer.ImportOptions()
        assert options.scale_pixels_per_meter == 10.0

    def test_default_auto_control_points(self):
        """Default auto_create_control_points is False."""
        options = opendrive_importer.ImportOptions()
        assert options.auto_create_control_points is False

    def test_default_verbose(self):
        """Default verbose is False."""
        options = opendrive_importer.ImportOptions()
        assert options.verbose is False


class TestImportResultGeometryConversions:
    """Tests for geometry conversion tracking."""

    def test_geometry_conversions_empty_by_default(self):
        """Geometry conversions list is empty by default."""
        result = ImportResult()
        assert result.geometry_conversions == []

    def test_geometry_conversions_can_track(self):
        """Geometry conversions can be tracked."""
        result = ImportResult()
        result.geometry_conversions.append("spiral to arc")
        result.geometry_conversions.append("clothoid simplified")

        assert len(result.geometry_conversions) == 2

    def test_connecting_roads_count(self):
        """Connecting roads are counted separately."""
        result = ImportResult(
            success=True,
            roads_imported=10,
            connecting_roads_imported=5
        )

        assert result.roads_imported == 10
        assert result.connecting_roads_imported == 5

    def test_control_points_created(self):
        """Control points created are tracked."""
        result = ImportResult(
            success=True,
            control_points_created=4
        )

        assert result.control_points_created == 4


class TestImportedOriginBackProjection:
    """Tests for back-projection of OpenDRIVE header offsets to lat/lon."""

    @pytest.fixture
    def importer_with_georef(self):
        """Importer whose odr_data carries a geo_reference and non-zero header offsets."""
        project = Project()
        imp = OpenDriveImporter(project, None, 1000, 800)
        imp.odr_data = Mock()
        imp.odr_data.geo_reference = "+proj=tmerc +lat_0=57.0 +lon_0=15.0 +datum=WGS84 +units=m"
        imp.odr_data.header = Mock()
        return imp

    def test_back_project_non_zero_offsets(self, importer_with_georef):
        """Non-zero header offsets are back-projected and stored on project."""
        from pyproj import Proj
        proj = Proj(importer_with_georef.odr_data.geo_reference)
        # Forward-project a known point so we can round-trip it
        expected_lon, expected_lat = 15.01, 57.01
        x, y = proj(expected_lon, expected_lat)

        imp = importer_with_georef
        imp.odr_data.header.offset_x = x
        imp.odr_data.header.offset_y = y
        imp.odr_data.header.offset_z = 0.0
        imp.odr_data.header.offset_hdg = 0.0
        imp.odr_data.roads = []
        imp.odr_data.junctions = []
        imp.odr_data.junction_groups = []
        imp.odr_data.signals = []
        imp.odr_data.objects = []
        imp.odr_data.parkings = []

        imp._preserve_geo_reference()

        assert imp.project.imported_origin_latitude == pytest.approx(expected_lat, abs=1e-6)
        assert imp.project.imported_origin_longitude == pytest.approx(expected_lon, abs=1e-6)

    def test_zero_offsets_not_stored(self, importer_with_georef):
        """Zero header offsets do not populate imported_origin fields."""
        imp = importer_with_georef
        imp.odr_data.header.offset_x = 0.0
        imp.odr_data.header.offset_y = 0.0
        imp.odr_data.header.offset_z = 0.0
        imp.odr_data.header.offset_hdg = 0.0

        imp._preserve_geo_reference()

        assert imp.project.imported_origin_latitude is None
        assert imp.project.imported_origin_longitude is None

    def test_bad_proj_string_does_not_raise(self):
        """A malformed geo_reference is handled gracefully."""
        project = Project()
        imp = OpenDriveImporter(project, None, 1000, 800)
        imp.odr_data = Mock()
        imp.odr_data.geo_reference = "INVALID_PROJ_STRING"
        imp.odr_data.header = Mock()
        imp.odr_data.header.offset_x = 1000.0
        imp.odr_data.header.offset_y = 2000.0

        imp._preserve_geo_reference()  # Must not raise

        assert project.imported_origin_latitude is None
        assert project.imported_origin_longitude is None
