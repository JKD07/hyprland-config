import json
import unittest
from unittest.mock import patch

import workspaces


def monitor(name, active, *, focused=False, disabled=False, mirror="none"):
    return {
        "name": name, "disabled": disabled, "mirrorOf": mirror, "focused": focused,
        "activeWorkspace": {"address": str(active), "id": active},
    }


def workspace(address, output, *, kind="normal", windows=1):
    return {
        "address": str(address), "monitor": output, "type": kind, "windows": windows,
        "id": address if isinstance(address, int) else -100,
    }


class WorkspaceTests(unittest.TestCase):
    def test_move_all_regular_workspaces_to_preferred_external_focus_last(self):
        monitors = [
            monitor("eDP-1", 2, focused=True), monitor("DP-1", 13),
            monitor("HDMI-A-1", 1), monitor("HDMI-A-2", 14, mirror="HDMI-A-1"),
        ]
        existing = [
            workspace(2, "eDP-1"), workspace(1, "HDMI-A-1"), workspace(13, "DP-1"),
            workspace('name:Notes "Études"', "eDP-1"),
            workspace("special:magic", "eDP-1", kind="special"),
        ]
        laptop, external = workspaces.outputs(monitors)
        self.assertEqual(workspaces.move_commands(monitors, existing, laptop, external, None), [
            'hl.dsp.workspace.move({workspace="13", monitor="HDMI-A-1"})',
            'hl.dsp.workspace.move({workspace="name:Notes \\"Études\\"", monitor="HDMI-A-1"})',
            'hl.dsp.workspace.move({workspace="2", monitor="HDMI-A-1"})',
        ])

    def test_mirrored_and_disabled_outputs_do_not_count_as_external(self):
        laptop = monitor("eDP-1", 1)
        mirror = monitor("DP-1", 2, mirror="eDP-1")
        disabled = monitor("HDMI-A-1", 3, disabled=True)
        self.assertEqual(workspaces.outputs([laptop, mirror, disabled]), (laptop, None))

    def test_docked_login_clears_slot_taken_by_filler_before_quiet_launches(self):
        laptop = monitor("eDP-1", 2, focused=True)
        external = monitor("HDMI-A-1", 1)
        responses = [
            [laptop, external], [workspace(2, "eDP-1"), workspace(1, "HDMI-A-1")],
            [monitor("eDP-1", 3), monitor("HDMI-A-1", 2, focused=True)],
            [workspace(2, "HDMI-A-1"), workspace(3, "eDP-1", windows=0), workspace(11, "HDMI-A-1")],
        ]
        with patch.object(workspaces, "hyprctl", side_effect=map(json.dumps, responses)), \
             patch.object(workspaces, "dispatch") as dispatch:
            self.assertEqual(workspaces.reconcile(login=True), "12")
        moves, renumber, launches = [call.args[0] for call in dispatch.call_args_list]
        self.assertEqual(moves, ['hl.dsp.workspace.move({workspace="2", monitor="HDMI-A-1"})'])
        self.assertEqual(renumber, ['hl.dsp.workspace.change_id({workspace="3", id=12})'])
        self.assertEqual(launches.pop(), 'hl.dsp.focus({workspace="1"})')
        for command, number, app in zip(launches, (1, 2, 3, 6, 10),
                                       ("opt/zen/zen", "kitty", "chatgpt", "md.obsidian.Obsidian", "virt-manager"),
                                       strict=True):
            self.assertIn(app, command)
            self.assertIn(f'workspace="{number} silent"', command)
            self.assertIn('monitor="HDMI-A-1 silent"', command)
            self.assertIn('no_initial_focus=true', command)
            self.assertIn('suppress_event="activate"', command)

    def test_hotplug_moves_work_without_relaunching_and_unplug_leaves_migration_to_hyprland(self):
        laptop = monitor("eDP-1", 7, focused=True)
        external = monitor("DP-3", 1)
        blank_laptop = monitor("eDP-1", 2)
        responses = [
            [laptop], [laptop, external], [workspace(7, "eDP-1"), workspace(1, "DP-3")],
            [blank_laptop, external], [laptop],
        ]
        with patch.object(workspaces, "hyprctl", side_effect=map(json.dumps, responses)), \
             patch.object(workspaces, "dispatch") as dispatch:
            placeholder = workspaces.reconcile(login=True)
            placeholder = workspaces.reconcile(placeholder)
            self.assertEqual(placeholder, "2")
            self.assertIsNone(workspaces.reconcile(placeholder))
        launches, moves = [call.args[0] for call in dispatch.call_args_list]
        self.assertEqual(launches, [*workspaces.launch_commands("eDP-1"), 'hl.dsp.focus({workspace="1"})'])
        self.assertEqual(moves, ['hl.dsp.workspace.move({workspace="7", monitor="DP-3"})'])

    def test_keep_only_empty_generated_laptop_workspace_on_subsequent_hotplug(self):
        laptop = monitor("eDP-1", 11, focused=True)
        external = monitor("HDMI-A-1", 1)
        monitors = [laptop, external]
        blank = workspace(11, "eDP-1", windows=0)
        unrelated_empty = workspace(12, "DP-3", windows=0)
        self.assertEqual(workspaces.move_commands(monitors, [blank, unrelated_empty], laptop, external, "11"), [
            'hl.dsp.workspace.move({workspace="12", monitor="HDMI-A-1"})',
        ])
        self.assertEqual(workspaces.move_commands(monitors, [workspace(11, "eDP-1")], laptop, external, "11"), [
            'hl.dsp.workspace.move({workspace="11", monitor="HDMI-A-1"})',
        ])
