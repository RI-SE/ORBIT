"""Tests for undoing road property edits."""

from types import SimpleNamespace

from orbit.gui.undo_commands import ModifyRoadCommand
from orbit_core.models import Junction, Project, Road, Signal


def _window(project):
    image_view = SimpleNamespace(remove_road_lanes=lambda road_id: None,
                                 add_road_lanes_graphics=lambda road, scale: None)
    return SimpleNamespace(project=project, image_view=image_view,
                           get_current_scale=lambda: (1.0, 1.0), _refresh_trees=lambda: None)


def test_undo_keeps_links_signals_and_order():
    project = Project()
    first, edited, last = Road(name='a'), Road(name='b'), Road(name='c')
    for road_id, road in zip('123', (first, edited, last)):
        road.id = road_id
    first.successor_id = edited.id
    project.roads = [first, edited, last]
    junction = Junction(name='j')
    junction.connected_road_ids = [edited.id]
    project.junctions = [junction]
    signal = Signal(position=(0.0, 0.0))
    signal.road_id = edited.id
    project.signals = [signal]

    old_data = edited.to_dict()
    edited.name = 'renamed'
    cmd = ModifyRoadCommand(_window(project), edited.id, old_data, edited.to_dict())
    cmd.redo()
    cmd.undo()

    assert [r.name for r in project.roads] == ['a', 'b', 'c']
    assert first.successor_id == '2'
    assert junction.connected_road_ids == ['2']
    assert signal.road_id == '2'
    cmd.redo()
    assert project.roads[1].name == 'renamed'
