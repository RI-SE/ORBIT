"""
Lane section data model for ORBIT.

Represents a lane section in OpenDRIVE format - a segment of a road with
a fixed number of lanes.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .lane import Lane, default_center_lane, split_road_marks


def with_center_lane(lanes: List[Lane]) -> List[Lane]:
    """Lanes with the default centre lane inserted (before the right lanes) if none exists.

    Older files stored some sections without lane 0; export always wrote a default one.
    """
    if lanes and all(lane.id != 0 for lane in lanes):
        right_start = next((i for i, lane in enumerate(lanes) if lane.id < 0), len(lanes))
        lanes.insert(right_start, default_center_lane())
    return lanes


@dataclass
class LaneSection:
    """
    Represents a lane section in OpenDRIVE.

    Lane sections partition roads whenever the number or function of lanes changes.
    Each section contains a fixed set of lanes and is defined by its start position
    along the road reference line.

    Attributes:
        section_number: Sequential number for display (1, 2, 3, ...)
        s_start: Starting position along centerline in pixels (from road start)
        s_end: Ending position along centerline in pixels
        single_side: Optional flag for single-side sections ("left", "right", or None)
        lanes: List of Lane objects in this section
        end_point_index: Optional point index where this section ends (None = end of road)
    """
    section_number: int
    s_start: float
    s_end: float
    single_side: Optional[str] = None  # "left", "right", or None
    lanes: List[Lane] = field(default_factory=list)
    end_point_index: Optional[int] = None  # Track which point this section ends at

    def get_length_pixels(self) -> float:
        """Get the length of this section in pixels."""
        return self.s_end - self.s_start

    def lane_counts(self) -> Tuple[int, int]:
        """Number of (left, right) lanes actually in this section.

        Derived from the lanes themselves, so it can never drift from them.
        The center lane (id 0) counts as neither side.
        """
        left = sum(1 for lane in self.lanes if lane.id > 0)
        right = sum(1 for lane in self.lanes if lane.id < 0)
        return left, right

    def contains_s_coordinate(self, s: float) -> bool:
        """
        Check if the given s-coordinate falls within this section.

        Args:
            s: S-coordinate in pixels along the centerline

        Returns:
            True if s is in range [s_start, s_end)
        """
        return self.s_start <= s < self.s_end

    def split_at_s(
        self, s: float, new_section_number: int,
        split_point_index: Optional[int] = None,
        split_offset_m: Optional[float] = None,
    ) -> Tuple['LaneSection', 'LaneSection']:
        """
        Split this section at the given s-coordinate.

        Creates two new sections with duplicated lane properties.

        Args:
            s: S-coordinate where to split (must be within this section)
            new_section_number: Section number for the second (new) section
            split_point_index: Optional point index where the split occurs
            split_offset_m: Split distance from this section's start in metres; when given,
                road marks are divided at it, otherwise both halves keep every mark

        Returns:
            Tuple of (first_section, second_section)

        Raises:
            ValueError: If s is not within this section's range
        """
        if not self.contains_s_coordinate(s) and s != self.s_end:
            raise ValueError(f"Split point {s} is not within section range [{self.s_start}, {self.s_end}]")

        first_lanes, second_lanes = self._split_lanes(split_offset_m)

        # Create first section (keeps original number, ends at split point)
        first_section = LaneSection(
            section_number=self.section_number,
            s_start=self.s_start,
            s_end=s,
            single_side=self.single_side,
            lanes=first_lanes,
            end_point_index=split_point_index  # Track where this section ends
        )

        # Create second section (gets new number, starts at split point)
        second_section = LaneSection(
            section_number=new_section_number,
            s_start=s,
            s_end=self.s_end,
            single_side=self.single_side,
            lanes=second_lanes,
            end_point_index=self.end_point_index  # Inherit original end point
        )

        return first_section, second_section

    def _split_lanes(self, split_offset_m: Optional[float]) -> Tuple[List[Lane], List[Lane]]:
        """Two copies of the lanes, with road marks divided at split_offset_m when known."""
        first, second = self._duplicate_lanes(), self._duplicate_lanes()
        if split_offset_m is not None:
            for lane_a, lane_b in zip(first, second):
                lane_a.road_marks, lane_b.road_marks = split_road_marks(lane_a.road_marks, split_offset_m)
        return first, second

    def _duplicate_lanes(self) -> List[Lane]:
        """
        Create deep copies of all lanes in this section.

        Returns:
            List of new Lane objects with same properties
        """
        from copy import deepcopy
        return [deepcopy(lane) for lane in self.lanes]

    def add_lane(self, lane: Lane) -> None:
        """Add a lane to this section."""
        # Remove existing lane with same ID if present
        self.lanes = [existing for existing in self.lanes if existing.id != lane.id]
        self.lanes.append(lane)
        # Sort lanes by ID for consistent ordering
        self.lanes.sort(key=lambda lane: lane.id)

    def remove_lane(self, lane_id: int) -> None:
        """Remove a lane by ID."""
        self.lanes = [lane for lane in self.lanes if lane.id != lane_id]

    def get_lane(self, lane_id: int) -> Optional[Lane]:
        """Get a lane by ID."""
        for lane in self.lanes:
            if lane.id == lane_id:
                return lane
        return None

    def get_lanes_sorted(self) -> List[Lane]:
        """
        Get lanes sorted left to right for display.

        Returns lanes in order: [2, 1, 0, -1, -2] (left to right)
        """
        return sorted(self.lanes, key=lambda lane: -lane.id)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            'section_number': self.section_number,
            's_start': self.s_start,
            's_end': self.s_end,
            'single_side': self.single_side,
            'lanes': [lane.to_dict() for lane in self.lanes],
            'end_point_index': self.end_point_index
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LaneSection':
        """Create from dictionary; sections from older files without a centre lane get the default one."""
        lanes_data = data.get('lanes', [])
        lanes = with_center_lane([Lane.from_dict(lane_data) for lane_data in lanes_data])

        return cls(
            section_number=data['section_number'],
            s_start=data['s_start'],
            s_end=data['s_end'],
            single_side=data.get('single_side'),
            lanes=lanes,
            end_point_index=data.get('end_point_index')  # Backward compatible
        )

    def __repr__(self) -> str:
        return (
            f"LaneSection(num={self.section_number}, "
            f"s=[{self.s_start:.1f}, {self.s_end:.1f}], "
            f"lanes={len(self.lanes)})"
        )
